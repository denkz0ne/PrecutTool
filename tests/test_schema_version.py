import sqlite3
from pathlib import Path

import pytest

from bf_highlight.db import connect


EXPECTED_SCHEMA_VERSION = 3


def test_new_database_records_current_schema_version(tmp_path: Path):
    database_path = tmp_path / "new.sqlite"

    db = connect(database_path)
    try:
        assert db.execute("PRAGMA user_version").fetchone()[0] == EXPECTED_SCHEMA_VERSION
    finally:
        db.close()


def test_unversioned_database_migrates_without_losing_project_data(tmp_path: Path):
    database_path = tmp_path / "legacy.sqlite"
    db = connect(database_path)
    db.execute("INSERT INTO projects(id, name, input_dir) VALUES(7, 'Keep me', 'synthetic-input')")
    db.execute("INSERT INTO app_settings(key, value_json) VALUES('preview_volume', '0.4')")
    db.commit()
    db.execute("PRAGMA user_version = 0")
    db.close()

    migrated = connect(database_path)
    try:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == EXPECTED_SCHEMA_VERSION
        assert tuple(migrated.execute("SELECT id, name, input_dir FROM projects WHERE id = 7").fetchone()) == (
            7,
            "Keep me",
            "synthetic-input",
        )
        assert migrated.execute("SELECT value_json FROM app_settings WHERE key = 'preview_volume'").fetchone()[0] == "0.4"
    finally:
        migrated.close()


def test_newer_schema_is_rejected_before_any_schema_ddl(tmp_path: Path):
    database_path = tmp_path / "future.sqlite"
    db = sqlite3.connect(database_path)
    db.execute("CREATE TABLE future_only (value TEXT NOT NULL)")
    db.execute("INSERT INTO future_only VALUES ('preserve')")
    db.execute(f"PRAGMA user_version = {EXPECTED_SCHEMA_VERSION + 1}")
    db.commit()
    db.close()

    with pytest.raises(ValueError, match="newer"):
        connect(database_path)

    check = sqlite3.connect(database_path)
    try:
        assert check.execute("PRAGMA user_version").fetchone()[0] == EXPECTED_SCHEMA_VERSION + 1
        assert [row[0] for row in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'")] == [
            "future_only"
        ]
        assert check.execute("SELECT value FROM future_only").fetchone()[0] == "preserve"
    finally:
        check.close()
