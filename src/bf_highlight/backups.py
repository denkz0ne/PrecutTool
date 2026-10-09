from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from uuid import uuid4


def create_database_backup(database_path: Path, backup_directory: Path) -> Path:
    source_path = Path(database_path).resolve()
    if not source_path.is_file():
        raise FileNotFoundError("The project database does not exist.")
    backup_directory = Path(backup_directory).resolve()
    backup_directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    destination = backup_directory / f"precuttool-{stamp}-{uuid4().hex[:8]}.sqlite"
    source = sqlite3.connect(source_path)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
        check = target.execute("PRAGMA quick_check").fetchone()
        if not check or check[0] != "ok":
            raise sqlite3.DatabaseError("The database backup failed its integrity check.")
        target.commit()
    except Exception:
        target.close()
        source.close()
        destination.unlink(missing_ok=True)
        raise
    target.close()
    source.close()
    return destination
