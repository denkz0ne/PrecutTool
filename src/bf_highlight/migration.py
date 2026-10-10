from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .db import connect


LEGACY_TABLES = {"projects", "videos", "events", "highlights"}
COUNTED_TABLES = ("projects", "videos", "events", "highlights")


def migrate_legacy_database(source: str | Path, destination: str | Path, ffprobe: str | Path | None = None) -> dict[str, int]:
    """Copy a legacy PrecutTool SQLite snapshot and migrate only the copy."""
    source_path = Path(source).expanduser().resolve()
    destination_path = Path(destination).expanduser().resolve()
    if source_path == destination_path:
        raise ValueError("Source and destination must be different files.")
    if not source_path.is_file():
        raise FileNotFoundError("The selected legacy database does not exist.")
    if destination_path.exists():
        raise FileExistsError(f"Migration destination already exists: {destination_path}")

    source_uri = source_path.as_uri() + "?mode=ro"
    temporary_path: Path | None = None
    try:
        with closing(sqlite3.connect(source_uri, uri=True, timeout=5.0)) as source_db:
            tables = {
                row[0]
                for row in source_db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            missing = LEGACY_TABLES - tables
            if missing:
                raise ValueError("The selected file is not a PrecutTool database.")
            counts = {
                table: int(source_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in COUNTED_TABLES
            }
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = destination_path.with_name(f".{destination_path.name}.migration.tmp")
            if temporary_path.exists():
                raise FileExistsError("A prior migration temporary file exists; inspect it before retrying.")
            with closing(sqlite3.connect(temporary_path)) as copied_db:
                source_db.backup(copied_db)

        migrated_db = connect(temporary_path)
        if ffprobe is not None:
            from .ingest import backfill_recording_times

            backfill_recording_times(migrated_db, Path(ffprobe))
            migrated_db.commit()
        migrated_db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        migrated_db.execute("PRAGMA journal_mode=DELETE")
        migrated_db.close()

        with closing(sqlite3.connect(temporary_path)) as verification_db:
            integrity = verification_db.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise sqlite3.DatabaseError("The copied PrecutTool database failed its integrity check.")
            if verification_db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise sqlite3.DatabaseError("The copied PrecutTool database contains broken references.")

        # Hard-link creation fails if another process created the target meanwhile.
        destination_path.hardlink_to(temporary_path)
        temporary_path.unlink()
        temporary_path = None
        return counts
    except sqlite3.DatabaseError as exc:
        raise ValueError("The selected file is not a readable PrecutTool SQLite database.") from exc
    finally:
        if temporary_path is not None:
            for path in (temporary_path, Path(str(temporary_path) + "-wal"), Path(str(temporary_path) + "-shm")):
                path.unlink(missing_ok=True)
