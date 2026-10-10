import hashlib
import importlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest

from bf_highlight.db import SCHEMA_VERSION, connect
from bf_highlight.cli import build_parser


def _restore_api():
    if importlib.util.find_spec("bf_highlight.restore") is None:
        pytest.fail("bf_highlight.restore is not implemented")
    return importlib.import_module("bf_highlight.restore")


def _write_database(path: Path, name: str, preview_volume: str = "0.4") -> None:
    db = connect(path)
    db.execute("INSERT INTO projects(id, name, input_dir) VALUES(2, ?, 'synthetic-input')", (name,))
    db.execute("INSERT INTO videos(id, project_id, path, sha256, size_bytes, duration, fps, width, height, video_codec, audio_codec) VALUES(5, 2, 'synthetic.mp4', 'synthetic-hash', 10, 10, 30, 640, 360, 'h264', 'aac')")
    db.execute("INSERT INTO events(id, video_id, timestamp, event_type, confidence, signals_json) VALUES(6, 5, 2.5, 'kill', 0.9, '{}')")
    db.execute("INSERT INTO highlights(id, video_id, start, end, category, status, tags, notes, confidence, kills_json) VALUES(7, 5, 1, 4, 'HIGHLIGHT', 'selected', 'keep-tag', 'keep-note', 0.9, '[2.5]')")
    db.execute("INSERT INTO app_settings(key, value_json) VALUES('last_active_project_id', '2')")
    db.execute("INSERT INTO app_settings(key, value_json) VALUES('preview_volume', ?)", (preview_volume,))
    db.commit()
    db.close()


def _project_name(path: Path) -> str:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT name FROM projects WHERE id = 2").fetchone()[0]
    finally:
        db.close()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_restore_migrates_a_copy_and_keeps_verified_snapshot(tmp_path: Path):
    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    _write_database(active, "Old project", "0.25")
    _write_database(source, "Restored project", "0.75")
    legacy_source = sqlite3.connect(source)
    legacy_source.execute("PRAGMA user_version = 0")
    legacy_source.commit()
    legacy_source.close()
    source_hash = _sha256(source)

    result = _restore_api().restore_database(active, source, tmp_path / "backups")

    assert _project_name(active) == "Restored project"
    assert result.snapshot_path.is_file()
    assert _project_name(result.snapshot_path) == "Old project"
    assert source.read_bytes() and _sha256(source) == source_hash
    restored = sqlite3.connect(active)
    try:
        assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert restored.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert tuple(restored.execute("SELECT status, tags, notes FROM highlights WHERE id = 7").fetchone()) == (
            "selected",
            "keep-tag",
            "keep-note",
        )
        assert restored.execute("SELECT value_json FROM app_settings WHERE key = 'last_active_project_id'").fetchone()[0] == "2"
        assert restored.execute("SELECT value_json FROM app_settings WHERE key = 'preview_volume'").fetchone()[0] == "0.25"
    finally:
        restored.close()


def test_restore_backfills_missing_video_time_from_embedded_metadata(tmp_path: Path, monkeypatch):
    import bf_highlight.ingest as ingest_module
    restore_module = _restore_api()
    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    video = tmp_path / "Minecraft 2026.10.08 - 20.46.23.47.DVR.mp4"
    video.write_bytes(b"synthetic video")
    _write_database(active, "Current project")
    _write_database(source, "Legacy project")
    db = sqlite3.connect(source)
    db.execute("UPDATE videos SET path = ?, recording_time_utc = '', recording_time_source = 'unknown' WHERE id = 5", (str(video),))
    db.commit()
    db.close()
    monkeypatch.setattr(ingest_module, "probe_media", lambda _ffprobe, _path: {
        "format": {"tags": {"creation_time": "2026-10-08T18:46:23.000000Z"}}, "streams": []
    })

    staged = restore_module.validate_restore_source(source, active, ffprobe=Path("ffprobe"))
    try:
        restored = sqlite3.connect(staged)
        try:
            assert tuple(restored.execute(
                "SELECT recording_time_utc, recording_time_source FROM videos WHERE id = 5"
            ).fetchone()) == ("2026-10-08T18:46:23Z", "metadata")
        finally:
            restored.close()
    finally:
        restore_module._remove_sqlite_files(staged)


@pytest.mark.parametrize("source_kind", ["invalid", "wrong-schema", "newer-schema"])
def test_invalid_or_incompatible_source_never_changes_active_database(tmp_path: Path, source_kind: str):
    active = tmp_path / "active.sqlite"
    source = tmp_path / "bad.sqlite"
    _write_database(active, "Keep active")
    if source_kind == "invalid":
        source.write_text("not a sqlite file", encoding="utf-8")
    elif source_kind == "wrong-schema":
        sqlite3.connect(source).close()
    else:
        _write_database(source, "Future database")
        future = sqlite3.connect(source)
        future.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        future.commit()
        future.close()
    active_hash = _sha256(active)

    with pytest.raises((OSError, ValueError, sqlite3.DatabaseError)):
        _restore_api().validate_restore_source(source, active)

    assert _sha256(active) == active_hash
    assert _project_name(active) == "Keep active"


def test_restore_rejects_active_database_as_source(tmp_path: Path):
    active = tmp_path / "active.sqlite"
    _write_database(active, "Keep active")

    with pytest.raises(ValueError, match="active"):
        _restore_api().validate_restore_source(active, active)

    assert _project_name(active) == "Keep active"


def test_restore_includes_committed_source_wal_without_modifying_the_source(tmp_path: Path):
    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    _write_database(active, "Old project")
    _write_database(source, "Restored project")
    writer = sqlite3.connect(source)
    writer.execute("PRAGMA journal_mode = WAL")
    writer.execute("PRAGMA wal_autocheckpoint = 0")
    writer.execute("UPDATE projects SET name = 'WAL project' WHERE id = 2")
    writer.commit()
    source_wal = Path(str(source) + "-wal")
    assert source_wal.is_file()
    wal_hash = _sha256(source_wal)

    result = _restore_api().restore_database(active, source, tmp_path / "backups")

    assert _project_name(active) == "WAL project"
    assert source_wal.is_file() and _sha256(source_wal) == wal_hash
    assert _project_name(result.snapshot_path) == "Old project"
    writer.close()


def test_restore_quarantines_remaining_wal_sidecars_and_rollback_keeps_them_separate(tmp_path: Path, monkeypatch):
    import bf_highlight.restore as restore_module

    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    _write_database(active, "Old project")
    _write_database(source, "Restored project")
    wal = Path(str(active) + "-wal")
    shm = Path(str(active) + "-shm")
    create_backup = restore_module.create_database_backup

    def leave_residual_sidecars(database_path, backup_directory):
        snapshot = create_backup(database_path, backup_directory)
        wal.write_bytes(b"old-wal-sentinel")
        shm.write_bytes(b"old-shm-sentinel")
        return snapshot

    monkeypatch.setattr(restore_module, "create_database_backup", leave_residual_sidecars)

    result = restore_module.restore_database(active, source, tmp_path / "backups")

    assert _project_name(active) == "Restored project"
    assert not wal.exists() and not shm.exists()
    assert {path.read_bytes() for path in result.quarantined_sidecars} == {b"old-wal-sentinel", b"old-shm-sentinel"}

    restore_module.rollback_database(active, result.snapshot_path, result.quarantined_sidecars)

    assert _project_name(active) == "Old project"
    assert not wal.exists() and not shm.exists()
    assert all(path.exists() for path in result.quarantined_sidecars)


def test_atomic_replacement_failure_leaves_active_database_unchanged(tmp_path: Path, monkeypatch):
    restore_module = _restore_api()

    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    _write_database(active, "Old project")
    _write_database(source, "Restored project")
    active_hash = _sha256(active)
    real_replace = restore_module.os.replace

    def fail_staged_database_replace(source_path, destination_path):
        if Path(destination_path) == active and ".restore-" in Path(source_path).name:
            raise OSError("synthetic atomic replacement failure")
        return real_replace(source_path, destination_path)

    monkeypatch.setattr(restore_module.os, "replace", fail_staged_database_replace)

    with pytest.raises(OSError, match="synthetic atomic replacement failure"):
        restore_module.restore_database(active, source, tmp_path / "backups")

    assert _sha256(active) == active_hash
    assert _project_name(active) == "Old project"


def test_failed_rollback_keeps_current_database_snapshot_and_staged_copy(tmp_path: Path, monkeypatch):
    restore_module = _restore_api()
    active = tmp_path / "active.sqlite"
    source = tmp_path / "backup.sqlite"
    _write_database(active, "Old project")
    _write_database(source, "Restored project")
    result = restore_module.restore_database(active, source, tmp_path / "backups")
    real_replace = restore_module.os.replace

    def fail_rollback_replace(source_path, destination_path):
        if Path(destination_path) == active and ".restore-" in Path(source_path).name:
            raise OSError("synthetic rollback replacement failure")
        return real_replace(source_path, destination_path)

    monkeypatch.setattr(restore_module.os, "replace", fail_rollback_replace)

    with pytest.raises(OSError, match="synthetic rollback replacement failure"):
        restore_module.rollback_database(active, result.snapshot_path, result.quarantined_sidecars)

    assert _project_name(active) == "Restored project"
    assert _project_name(result.snapshot_path) == "Old project"
    assert list(tmp_path.glob(".active.sqlite.restore-*.sqlite"))


def test_finalize_restore_removes_only_quarantined_sidecars(tmp_path: Path):
    active = tmp_path / "active.sqlite"
    _write_database(active, "Restored project")
    wal = tmp_path / "active.sqlite.pre-restore-20261010-010203-123456-deadbeef-wal"
    unrelated = tmp_path / "keep.me"
    wal.write_bytes(b"stale wal")
    unrelated.write_bytes(b"preserve")

    _restore_api().finalize_restore(active, [wal])

    assert not wal.exists()
    assert unrelated.read_bytes() == b"preserve"


def test_finalize_restore_rejects_paths_outside_database_folder(tmp_path: Path):
    active = tmp_path / "data" / "active.sqlite"
    active.parent.mkdir()
    _write_database(active, "Restored project")
    outside = tmp_path / "active.sqlite.pre-restore-synthetic-wal"
    outside.write_bytes(b"preserve")

    with pytest.raises(ValueError, match="outside"):
        _restore_api().finalize_restore(active, [outside])

    assert outside.read_bytes() == b"preserve"


def test_restore_maintenance_commands_are_available():
    parser = build_parser()

    restore = parser.parse_args(["restore-db", "--source", "backup.sqlite"])
    rollback = parser.parse_args(["rollback-db", "--snapshot", "old.sqlite", "--sidecar", "old.sqlite-wal"])
    finalize = parser.parse_args(["finalize-db-restore", "--sidecar", "old.sqlite-wal"])

    assert restore.command == "restore-db" and restore.source == "backup.sqlite"
    assert rollback.command == "rollback-db" and rollback.sidecar == ["old.sqlite-wal"]
    assert finalize.command == "finalize-db-restore" and finalize.sidecar == ["old.sqlite-wal"]
