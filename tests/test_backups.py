import sqlite3
import logging
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.backups import create_database_backup
from bf_highlight.db import connect, default_project_id
from bf_highlight.review.app import create_app


class DatabaseBackupTests(unittest.TestCase):
    def test_backup_is_consistent_and_does_not_modify_the_source_database(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "data" / "precuttool.sqlite"
            db = connect(source)
            default_project_id(db)
            db.execute("INSERT INTO projects(name) VALUES('Backup fixture')")
            db.commit()
            db.close()

            backup = create_database_backup(source, root / "data" / "backups")

            copied = sqlite3.connect(backup)
            try:
                self.assertEqual("ok", copied.execute("PRAGMA quick_check").fetchone()[0])
                self.assertEqual(2, copied.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
            finally:
                copied.close()
            original = sqlite3.connect(source)
            try:
                self.assertEqual(2, original.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
            finally:
                original.close()
            self.assertTrue(os.path.samefile(root / "data" / "backups", backup.parent))

    def test_authenticated_api_downloads_a_verified_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "data" / "precuttool.sqlite"), "export_json": str(root / "data" / "highlights.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        response = client.post("/api/system/database-backup", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        self.assertIn('filename="precuttool-', response.headers["content-disposition"])
                        backup = root / "downloaded.sqlite"
                        backup.write_bytes(response.content)
                        copied = sqlite3.connect(backup)
                        try:
                            self.assertEqual("ok", copied.execute("PRAGMA quick_check").fetchone()[0])
                            self.assertEqual(1, copied.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
                        finally:
                            copied.close()
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
