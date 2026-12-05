import sqlite3
from pathlib import Path

import pytest

from bf_highlight.review.agent_database import (
    execute_database_batch,
    execute_database_sql,
    list_database_files,
    query_database,
)


def make_database(tmp_path: Path) -> tuple[Path, Path]:
    database = tmp_path / "state.sqlite"
    backups = tmp_path / "backups"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE clips (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        connection.execute("INSERT INTO clips (name) VALUES ('first')")
    return database, backups


def test_query_returns_rows_and_rejects_writes(tmp_path):
    database, backups = make_database(tmp_path)
    result = query_database(database, backups, "SELECT id, name FROM clips", [], None, 10)
    assert result["rows"] == [{"id": 1, "name": "first"}]
    with pytest.raises(ValueError, match="not authorized|prohibited|read-only"):
        query_database(database, backups, "DELETE FROM clips", [], None, 10)


def test_query_can_read_any_explicit_local_database(tmp_path):
    database, backups = make_database(tmp_path)
    external = tmp_path / "external.sqlite"
    with sqlite3.connect(external) as connection:
        connection.execute("CREATE TABLE notes (value TEXT)")
        connection.execute("INSERT INTO notes VALUES ('external')")
    result = query_database(database, backups, "SELECT value FROM notes", [], str(external), 10)
    assert result["database_path"] == str(external.resolve())
    assert result["rows"] == [{"value": "external"}]


def test_mutation_creates_backup_and_commits(tmp_path):
    database, backups = make_database(tmp_path)
    result = execute_database_sql(database, backups, "UPDATE clips SET name=? WHERE id=?", ["updated", 1])
    assert Path(result["backup_path"]).is_file()
    assert result["rows_affected"] == 1
    assert query_database(database, backups, "SELECT name FROM clips", [], None, 10)["rows"] == [{"name": "updated"}]


def test_database_batch_is_atomic_and_supports_arbitrary_database(tmp_path):
    database, backups = make_database(tmp_path)
    external = tmp_path / "external.sqlite"
    with sqlite3.connect(external) as connection:
        connection.execute("CREATE TABLE values_table (value INTEGER)")
    result = execute_database_batch(
        database,
        backups,
        [
            {"sql": "INSERT INTO values_table VALUES (?)", "parameters": [1]},
            {"sql": "INSERT INTO values_table VALUES (?)", "parameters": [2]},
        ],
        str(external),
    )
    assert Path(result["backup_path"]).is_file()
    assert result["database_path"] == str(external.resolve())
    assert len(result["statements"]) == 2
    assert query_database(database, backups, "SELECT value FROM values_table ORDER BY value", [], str(external), 10)["rows"] == [
        {"value": 1},
        {"value": 2},
    ]

    with pytest.raises(ValueError, match="failed and was rolled back"):
        execute_database_batch(
            database,
            backups,
            [
                {"sql": "INSERT INTO values_table VALUES (?)", "parameters": [3]},
                {"sql": "INSERT INTO missing_table VALUES (?)", "parameters": [4]},
            ],
            str(external),
        )
    assert query_database(database, backups, "SELECT value FROM values_table ORDER BY value", [], str(external), 10)["rows"] == [
        {"value": 1},
        {"value": 2},
    ]


def test_mutation_rolls_back_invalid_sql_and_prevents_multi_statement(tmp_path):
    database, backups = make_database(tmp_path)
    with pytest.raises(ValueError, match="rolled back"):
        execute_database_sql(database, backups, "DELETE FROM missing_table", [])
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM clips").fetchone()[0] == 1
    with pytest.raises(ValueError, match="failed and was rolled back"):
        execute_database_sql(database, backups, "DELETE FROM clips; DELETE FROM clips", [])


def test_mutation_rejects_transaction_controls(tmp_path):
    database, backups = make_database(tmp_path)
    with pytest.raises(ValueError, match="Transaction control"):
        execute_database_sql(database, backups, "VACUUM", [])
    with pytest.raises(ValueError, match="Transaction control"):
        execute_database_sql(database, backups, "PRAGMA writable_schema=ON", [])


def test_write_authorizer_blocks_attached_databases_even_after_comments(tmp_path):
    database, backups = make_database(tmp_path)
    external = tmp_path / "external.sqlite"
    with pytest.raises(ValueError, match="failed and was rolled back"):
        execute_database_sql(
            database,
            backups,
            "-- a comment must not bypass SQLite's write authorizer\nATTACH DATABASE ? AS external",
            [str(external)],
        )
    assert not external.exists()
    assert query_database(database, backups, "SELECT COUNT(*) AS count FROM clips", [], None, 10)["rows"] == [{"count": 1}]


def test_database_file_listing_reports_integrity(tmp_path):
    database, backups = make_database(tmp_path)
    result = list_database_files(database, backups)
    assert result["items"][0]["active"] is True
    assert result["items"][0]["integrity"] == "ok"
