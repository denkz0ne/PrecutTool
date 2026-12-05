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
BLOCKED_SQL_FUNCTIONS = {"load_extension", "readfile", "writefile"}
MAX_BATCH_STATEMENTS = 100


def _resolve_database(active_database: Path, backup_directory: Path,
                      selected_path: str | None) -> Path:
    active = active_database.expanduser().resolve()
    candidate = active if selected_path is None else Path(selected_path).expanduser().resolve()
    if not candidate.is_file():
        raise ValueError("Database file is unavailable.")
    return candidate


def _serialize(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"base64": base64.b64encode(value).decode("ascii")}
    return value


def _readonly_authorizer(action, first, second, _database, _source):
    if action in READ_ACTIONS:
        if action == sqlite3.SQLITE_FUNCTION and (second or first or "").lower() in BLOCKED_SQL_FUNCTIONS:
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
    if action == sqlite3.SQLITE_FUNCTION and (second or first or "").lower() in BLOCKED_SQL_FUNCTIONS:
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


def query_database(active_database: Path, backup_directory: Path, sql: str,
                   parameters: list[Any], selected_path: str | None,
                   limit: int) -> dict[str, Any]:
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


def _validate_write_statement(sql: str, parameters: list[Any]) -> None:
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Each database statement must contain SQL.")
    if not isinstance(parameters, list):
        raise ValueError("Statement parameters must be a list.")
    first_word = re.match(r"\s*([A-Za-z]+)", sql)
    if first_word and first_word.group(1).upper() in BLOCKED_SQL_PREFIXES:
        raise ValueError("Transaction control and unsafe PRAGMAs are managed internally.")


def execute_database_batch(active_database: Path, backup_directory: Path,
                           statements: list[dict[str, Any]],
                           selected_path: str | None = None) -> dict[str, Any]:
    path = _resolve_database(active_database, backup_directory, selected_path)
    if not isinstance(statements, list) or not 1 <= len(statements) <= MAX_BATCH_STATEMENTS:
        raise ValueError(f"Provide between 1 and {MAX_BATCH_STATEMENTS} database statements.")

    normalized = []
    for statement in statements:
        if not isinstance(statement, dict) or set(statement) - {"sql", "parameters"}:
            raise ValueError("Each statement must contain only sql and parameters.")
        sql = statement.get("sql")
        parameters = statement.get("parameters", [])
        _validate_write_statement(sql, parameters)
        normalized.append((sql, parameters))

    backup_directory.mkdir(parents=True, exist_ok=True)
    backup_path = create_database_backup(path, backup_directory)
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.set_authorizer(_write_authorizer)
        results = []
        for sql, parameters in normalized:
            cursor = connection.execute(sql, parameters)
            results.append({
                "rows_affected": max(0, cursor.rowcount),
                "last_insert_id": cursor.lastrowid,
            })
        connection.set_authorizer(None)
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchmany(20)
        integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
        if foreign_key_errors:
            raise ValueError("Statements would leave foreign-key violations. Changes were rolled back.")
        if integrity != "ok":
            raise ValueError("Database integrity check failed. Changes were rolled back.")
        connection.commit()
        return {
            "database_path": str(path),
            "backup_path": str(backup_path),
            "statements": results,
            "integrity": integrity,
        }
    except Exception as error:
        connection.set_authorizer(None)
        if connection.in_transaction:
            connection.rollback()
        if isinstance(error, ValueError):
            raise
        if isinstance(error, sqlite3.DatabaseError):
            raise ValueError(f"Database statement failed and was rolled back: {error}") from None
        raise
    finally:
        connection.close()


def execute_database_sql(active_database: Path, backup_directory: Path, sql: str,
                         parameters: list[Any], selected_path: str | None = None) -> dict[str, Any]:
    result = execute_database_batch(
        active_database,
        backup_directory,
        [{"sql": sql, "parameters": parameters}],
        selected_path,
    )
    statement = result["statements"][0]
    return {
        "database_path": result["database_path"],
        "backup_path": result["backup_path"],
        "rows_affected": statement["rows_affected"],
        "last_insert_id": statement["last_insert_id"],
        "integrity": result["integrity"],
    }
