from __future__ import annotations

import os
import re
import sqlite3
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from .backups import create_database_backup
from .db import SCHEMA_VERSION, connect


REQUIRED_TABLES = {"projects", "videos", "events", "highlights"}
SIDECARS = ("-wal", "-shm")


@dataclass(frozen=True)
class RestoreResult:
    snapshot_path: Path
    quarantined_sidecars: tuple[Path, ...]


def _same_file(source_path: Path, active_path: Path) -> bool:
    if source_path == active_path:
        return True
    try:
        return os.path.samefile(source_path, active_path)
    except FileNotFoundError:
        return False


def _check_integrity(db: sqlite3.Connection) -> None:
    result = [str(row[0]) for row in db.execute("PRAGMA integrity_check").fetchall()]
    if result != ["ok"]:
        raise sqlite3.DatabaseError("The database failed its integrity check.")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise sqlite3.DatabaseError("The database contains broken references.")


def _new_temp_path(directory: Path, prefix: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix=".sqlite", dir=directory)
    os.close(descriptor)
    return Path(name)


def _remove_sqlite_files(path: Path) -> None:
    for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        candidate.unlink(missing_ok=True)


def _copy_database(source: sqlite3.Connection, destination_path: Path) -> None:
    destination = sqlite3.connect(destination_path)
    try:
        source.backup(destination)
        destination.commit()
    finally:
        destination.close()


def _preserve_current_app_settings(snapshot_path: Path, staged_path: Path) -> None:
    snapshot_uri = snapshot_path.as_uri() + "?mode=ro"
    snapshot = sqlite3.connect(snapshot_uri, uri=True, timeout=5.0)
    staged = sqlite3.connect(staged_path, timeout=5.0)
    try:
        settings = snapshot.execute(
            "SELECT key, value_json, updated_at FROM app_settings ORDER BY key"
        ).fetchall()
        staged.execute("BEGIN IMMEDIATE")
        staged.execute("DELETE FROM app_settings")
        staged.executemany(
            "INSERT INTO app_settings(key, value_json, updated_at) VALUES(?, ?, ?)", settings
        )
        staged.commit()
    except Exception:
        staged.rollback()
        raise
    finally:
        staged.close()
        snapshot.close()


def validate_restore_source(source_path: Path, active_path: Path, ffprobe: Path | None = None) -> Path:
    """Return a current-schema temporary copy; never modify source or active DB."""
    source_path = Path(source_path).expanduser().resolve(strict=True)
    active_path = Path(active_path).expanduser().resolve(strict=False)
    if _same_file(source_path, active_path):
        raise ValueError("Choose a backup file other than the active database.")
    if not source_path.is_file():
        raise FileNotFoundError("The selected database backup does not exist.")
    if not active_path.parent.is_dir():
        raise FileNotFoundError("The active database folder does not exist.")

    temporary_path = _new_temp_path(active_path.parent, f".{active_path.name}.restore-")
    try:
        source_uri = source_path.as_uri() + "?mode=ro"
        source = sqlite3.connect(source_uri, uri=True, timeout=5.0)
        try:
            _check_integrity(source)
            version = int(source.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise ValueError(
                    f"Backup schema version {version} is newer than this app supports ({SCHEMA_VERSION})."
                )
            tables = {
                str(row[0])
                for row in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            missing = REQUIRED_TABLES - tables
            if missing:
                raise ValueError("The selected file is not a compatible PrecutTool database.")
            _copy_database(source, temporary_path)
        finally:
            source.close()

        migrated = connect(temporary_path)
        try:
            if ffprobe is not None:
                from .ingest import backfill_recording_times

                backfill_recording_times(migrated, Path(ffprobe))
                migrated.commit()
            migrated.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            migrated.execute("PRAGMA journal_mode=DELETE")
            _check_integrity(migrated)
        finally:
            migrated.close()
        return temporary_path
    except Exception:
        _remove_sqlite_files(temporary_path)
        raise


def _quarantine_path(database_path: Path, suffix: str) -> Path:
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    return database_path.with_name(f"{database_path.name}.{suffix}-{stamp}-{uuid4().hex[:8]}")


def _quarantine_sidecars(database_path: Path, suffix: str) -> tuple[Path, ...]:
    moved: list[Path] = []
    try:
        for sidecar_suffix in SIDECARS:
            sidecar = Path(str(database_path) + sidecar_suffix)
            if not sidecar.exists():
                continue
            quarantine_path = Path(str(_quarantine_path(database_path, suffix)) + sidecar_suffix)
            os.replace(sidecar, quarantine_path)
            moved.append(quarantine_path)
    except Exception:
        for quarantined in reversed(moved):
            original = Path(str(database_path) + ("-wal" if quarantined.name.endswith("-wal") else "-shm"))
            if not original.exists():
                os.replace(quarantined, original)
        raise
    return tuple(moved)


def restore_database(active_path: Path, source_path: Path, backup_directory: Path, ffprobe: Path | None = None) -> RestoreResult:
    """Restore an offline database from a verified backup and preserve rollback state."""
    active_path = Path(active_path).expanduser().resolve(strict=True)
    source_path = Path(source_path).expanduser().resolve(strict=True)
    backup_directory = Path(backup_directory).expanduser().resolve(strict=False)
    staged_path = validate_restore_source(source_path, active_path, ffprobe=ffprobe)
    quarantined: tuple[Path, ...] = ()
    replaced = False
    try:
        snapshot_path = create_database_backup(active_path, backup_directory)
        _preserve_current_app_settings(snapshot_path, staged_path)
        quarantined = _quarantine_sidecars(active_path, "pre-restore")
        os.replace(staged_path, active_path)
        replaced = True
        return RestoreResult(snapshot_path=snapshot_path, quarantined_sidecars=quarantined)
    except Exception:
        if replaced:
            try:
                rollback_database(active_path, snapshot_path, quarantined)
            except Exception:
                # Keep the staged copy, snapshot, and quarantined sidecars for manual recovery.
                raise
        else:
            for quarantined_path in reversed(quarantined):
                original = Path(str(active_path) + ("-wal" if quarantined_path.name.endswith("-wal") else "-shm"))
                if not original.exists():
                    os.replace(quarantined_path, original)
        raise
    finally:
        if staged_path.exists() and not (replaced and active_path == staged_path):
            _remove_sqlite_files(staged_path)


def rollback_database(
    active_path: Path, snapshot_path: Path, quarantined_sidecars: Iterable[Path]
) -> tuple[Path, ...]:
    """Restore a verified snapshot; keep sidecars detached for manual recovery."""
    active_path = Path(active_path).expanduser().resolve(strict=True)
    snapshot_path = Path(snapshot_path).expanduser().resolve(strict=True)
    staged_path = validate_restore_source(snapshot_path, active_path)
    quarantined = tuple(Path(path).expanduser().resolve(strict=True) for path in quarantined_sidecars)
    try:
        failed_start_sidecars = _quarantine_sidecars(active_path, "failed-start")
        os.replace(staged_path, active_path)
        return (*quarantined, *failed_start_sidecars)
    except Exception:
        # Leave all recovery files, including the staged snapshot, available on failure.
        raise
    finally:
        if staged_path.exists() and active_path != staged_path:
            # Delete only after a successful replacement; otherwise retain for recovery.
            if active_path.is_file() and _same_file(staged_path, active_path):
                _remove_sqlite_files(staged_path)


def finalize_restore(active_path: Path, quarantined_sidecars: Iterable[Path]) -> None:
    """Remove quarantined WAL/SHM files after the restored DB passes startup checks."""
    active_path = Path(active_path).expanduser().resolve(strict=True)
    parent = active_path.parent.resolve(strict=True)
    sidecars = tuple(quarantined_sidecars)
    for raw_path in sidecars:
        candidate = Path(raw_path).expanduser().absolute()
        if candidate.parent != parent:
            raise ValueError("A quarantined database sidecar is outside the active database folder.")
        info = candidate.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            raise ValueError("A quarantined database sidecar cannot be a symlink or reparse point.")
        pattern = (
            rf"^{re.escape(active_path.name)}\."
            rf"(?:pre-restore|failed-start)-\d{{8}}-\d{{6}}-\d{{6}}-[0-9a-f]{{8}}(?:-wal|-shm)$"
        )
        if not re.fullmatch(pattern, candidate.name):
            raise ValueError("Only quarantined SQLite WAL/SHM sidecars can be finalized.")
    for raw_path in sidecars:
        Path(raw_path).expanduser().absolute().unlink()
