import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bf_highlight.cli import build_parser
from bf_highlight.migration import migrate_legacy_database


def create_legacy_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                input_dir TEXT NOT NULL DEFAULT '', work_dir TEXT NOT NULL DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE videos (
                id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE,
                sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                duration REAL NOT NULL, fps REAL NOT NULL, width INTEGER NOT NULL,
                height INTEGER NOT NULL, video_codec TEXT NOT NULL,
                audio_codec TEXT NOT NULL, audio_channels INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE events (
                id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL,
                timestamp REAL NOT NULL, event_type TEXT NOT NULL,
                confidence REAL NOT NULL, signals_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE highlights (
                id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL,
                start REAL NOT NULL, end REAL NOT NULL, category TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'manual', tags TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL,
                approved INTEGER, kills_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO projects(id, name, input_dir, work_dir)
                VALUES(1, 'Legacy Project', 'D:/captured', 'D:/edit');
            INSERT INTO videos(id, path, sha256, size_bytes, duration, fps, width, height,
                video_codec, audio_codec, audio_channels)
                VALUES(1, 'D:/captured/match.mp4', 'abc', 1024, 120.0, 60.0, 1920, 1080,
                'h264', 'aac', 2);
            INSERT INTO events(id, video_id, timestamp, event_type, confidence, signals_json)
                VALUES(1, 1, 42.25, 'kill', 0.95, '{"killfeed":"player"}');
            INSERT INTO highlights(id, video_id, start, end, category, status, confidence,
                approved, kills_json, tags, notes)
                VALUES(1, 1, 40.0, 48.0, 'KILL', 'manual', 0.95, 1, '[]', 'ace', 'keep');
            """
        )
        connection.commit()
    finally:
        connection.close()


class LegacyDatabaseMigrationTests(unittest.TestCase):
    def test_cli_accepts_legacy_migration_paths(self):
        args = build_parser().parse_args([
            "migrate-db", "--source", "old.sqlite", "--destination", "new.sqlite"
        ])
        self.assertEqual("migrate-db", args.command)
        self.assertEqual("old.sqlite", args.source)
        self.assertEqual("new.sqlite", args.destination)

    def test_migrates_a_snapshot_and_leaves_the_legacy_database_unchanged(self):
        with tempfile.TemporaryDirectory(prefix="PrecutTool migration ") as tmp:
            root = Path(tmp)
            source = root / "legacy.sqlite"
            destination = root / "new-profile" / "precuttool.sqlite"
            create_legacy_database(source)
            source_hash = hashlib.sha256(source.read_bytes()).hexdigest()

            result = migrate_legacy_database(source, destination)

            self.assertEqual(source_hash, hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual({"projects": 1, "videos": 1, "events": 1, "highlights": 1}, result)
            self.assertTrue(destination.is_file())
            with closing(sqlite3.connect(destination)) as migrated:
                self.assertEqual(("Legacy Project",), migrated.execute("SELECT name FROM projects WHERE id=1").fetchone())
                self.assertEqual(("D:/captured/match.mp4",), migrated.execute("SELECT path FROM videos WHERE id=1").fetchone())
                self.assertEqual((42.25, "kill"), migrated.execute("SELECT timestamp, event_type FROM events WHERE id=1").fetchone())
                self.assertEqual(("selected", "ace", "keep"), migrated.execute("SELECT status, tags, notes FROM highlights WHERE id=1").fetchone())
                self.assertIn("render_dirs", {row[1] for row in migrated.execute("PRAGMA table_info(projects)")})

    def test_migration_backfills_recording_timestamp_from_existing_video_metadata(self):
        with tempfile.TemporaryDirectory(prefix="PrecutTool migration time ") as tmp:
            root = Path(tmp)
            source = root / "legacy.sqlite"
            destination = root / "new-profile" / "precuttool.sqlite"
            video = root / "Minecraft 2026.10.08 - 20.46.23.47.DVR.mp4"
            video.write_bytes(b"synthetic video file")
            create_legacy_database(source)
            legacy = sqlite3.connect(source)
            legacy.execute("UPDATE videos SET path = ? WHERE id = 1", (str(video),))
            legacy.commit()
            legacy.close()

            probe = {"format": {"tags": {"creation_time": "2026-10-08T18:46:23.000000Z"}}, "streams": []}
            with patch("bf_highlight.ingest.probe_media", return_value=probe):
                migrate_legacy_database(source, destination, ffprobe=Path("ffprobe"))

            with closing(sqlite3.connect(destination)) as migrated:
                self.assertEqual(
                    ("2026-10-08T18:46:23Z", "metadata"),
                    migrated.execute("SELECT recording_time_utc, recording_time_source FROM videos WHERE id=1").fetchone(),
                )

    def test_rejects_a_non_precut_database_without_creating_a_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "other.sqlite"
            destination = root / "new.sqlite"
            connection = sqlite3.connect(source)
            try:
                connection.execute("CREATE TABLE unrelated(value TEXT)")
            finally:
                connection.close()
            with self.assertRaisesRegex(ValueError, "PrecutTool"):
                migrate_legacy_database(source, destination)
            self.assertFalse(destination.exists())

    def test_never_overwrites_an_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "legacy.sqlite"
            destination = root / "new.sqlite"
            create_legacy_database(source)
            destination.write_bytes(b"keep existing data")
            with self.assertRaisesRegex(FileExistsError, "already exists"):
                migrate_legacy_database(source, destination)
            self.assertEqual(b"keep existing data", destination.read_bytes())


if __name__ == "__main__":
    unittest.main()
