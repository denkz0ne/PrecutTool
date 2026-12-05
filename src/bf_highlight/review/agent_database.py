"""Safe, auditable SQLite access for the authenticated local MCP agent."""
from __future__ import annotations

import base64
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..backups import create_database_backup


READ_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}
READ_PRAGMAS = {
    "compile_options",
    "foreign_key_check",
    "foreign_key_list",
    "index_info",
    "index_list",
    "index_xinfo",
    "integrity_check",
    "quick_check",
    "table_info",
    "table_list",
    "table_xinfo",
}
BLOCKED_SQL_PREFIXES = {
    "ATTACH", "DETACH", "VACUUM", "PRAGMA", "BEGIN", "COMMIT", "END",
    "ROLLBACK", "SAVEPOINT", "RELEASE",
}


def _resolve_database(active_database: Path, backup_directory: Path, selected_path: str | None) -> Path:
    active = active_database.expanduser().resolve()
    if selected_path is None:
        candidate = active
    else:
        candidate = Path(selected_path).expanduser().resolve()
        backup_root = backup_directory.expanduser().resolve()
        if candidate != active and candidate.parent != backup_root:
            raise ValueError("Database path must be the active database or an application-managed backup.")
    if not candidate.is_file():
        raise ValueError("Database file is unavailable.")
    return candidate


def _serialize(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"base64": base64.b64encode(value).decode("ascii")}
    return value


def _readonly_authorizer(action, first, second, _database, _source):
    if action in READ_ACTIONS:
        if action == sqlite3.SQLITE_FUNCTION and (second or first or "").lower() in {"load_extension", "readfile", "writefile"}:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and (first or "").lower() in READ_PRAGMAS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _write_authorizer(action, first, second, _database, _source):
    blocked = {
        sqlite3.SQLITE_ATTACH,
        sqlite3.SQLITE_DETACH,
        sqlite3.SQLITE_PRAGMA,
        sqlite3.SQLITE_TRANSACTION,
        sqlite3.SQLITE_SAVEPOINT,
    }
    if action in blocked:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (second or first or "").lower() in {"load_extension", "readfile", "writefile"}:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _connect_readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.set_authorizer(_readonly_authorizer)
    return connection


def list_database_files(active_database: Path, backup_directory: Path) -> dict[str, Any]:
    active = active_database.expanduser().resolve()
    backup_root = backup_directory.expanduser().resolve()
    files = []
    for path in [active, *sorted(backup_root.glob("*.sqlite*"))]:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            connection = _connect_readonly(path)
            check = connection.execute("PRAGMA quick_check").fetchone()[0]
            connection.close()
        except sqlite3.DatabaseError as error:
            check = f"error: {error}"
        stat = path.stat()
        files.append({
            "path": str(path),
            "active": path == active,
            "size_bytes": stat.st_size,
            "modified_time": stat.st_mtime,
            "integrity": check,
        })
    return {"items": files}


def query_database(active_database: Path, backup_directory: Path, sql: str, parameters: list[Any],
                   selected_path: str | None, limit: int) -> dict[str, Any]:
    path = _resolve_database(active_database, backup_directory, selected_path)
    connection = _connect_readonly(path)
    try:
        cursor = connection.execute(sql, parameters)
        if cursor.description is None:
            raise ValueError("Read-only database tools accept queries that return rows.")
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchmany(limit + 1)
        return {
            "database_path": str(path),
            "columns": columns,
            "rows": [{key: _serialize(row[key]) for key in columns} for row in rows[:limit]],
            "truncated": len(rows) > limit,
        }
    except sqlite3.DatabaseError as error:
        raise ValueError(f"Database query failed: {error}") from None
    finally:
        connection.close()


def execute_database_sql(active_database: Path, backup_directory: Path, sql: str,
                         parameters: list[Any]) -> dict[str, Any]:
    path = active_database.expanduser().resolve()
    if not path.is_file():
        raise ValueError("Active database is unavailable.")
    first_word = re.match(r"\s*([A-Za-z]+)", sql)
    if first_word and first_word.group(1).upper() in BLOCKED_SQL_PREFIXES:
        raise ValueError("Use one data or schema statement. Transaction control and unsafe PRAGMAs are managed internally.")

    backup_directory.mkdir(parents=True, exist_ok=True)
    backup_path = create_database_backup(path, backup_directory)
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.set_authorizer(_write_authorizer)
        cursor = connection.execute(sql, parameters)
        connection.set_authorizer(None)
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchmany(20)
        integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
        if foreign_key_errors:
            raise ValueError("Statement would leave foreign-key violations. Changes were rolled back.")
        if integrity != "ok":
            raise ValueError("Database integrity check failed. Changes were rolled back.")
        row = {
            "backup_path": str(backup_path),
            "rows_affected": max(0, cursor.rowcount),
            "last_insert_id": cursor.lastrowid,
            "integrity": integrity,
        }
        connection.commit()
        return row
    except (sqlite3.DatabaseError, ValueError) as error:
        if connection.in_transaction:
            connection.rollback()
        if isinstance(error, ValueError):
            raise
        raise ValueError(f"Database statement failed and was rolled back: {error}") from None
    finally:
        connection.close()
