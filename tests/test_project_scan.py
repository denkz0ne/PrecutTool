import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.db import connect
from bf_highlight.review.app import project_scan_sources, scan_project_media, video_source_roots


class ProjectScanTests(unittest.TestCase):
    def test_new_project_requires_its_own_input_folder(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            fallback = root / "legacy"
            fallback.mkdir()
            db = connect(root / "test.sqlite")
            db.execute("INSERT INTO projects(name, input_dir, work_dir) VALUES(?, '', '')", ("Minecraft",))
            project_id = int(db.execute("SELECT id FROM projects WHERE name = 'Minecraft'").fetchone()[0])
            config = {"paths": {"sources": [str(fallback)]}}

            try:
                with self.assertRaisesRegex(ValueError, "No input folders configured"):
                    project_scan_sources(db, config, project_id)
                self.assertEqual([fallback], project_scan_sources(db, config, 1))
            finally:
                db.close()

    def test_video_source_roots_uses_its_project_input_folder(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            minecraft = root / "minecraft"
            minecraft.mkdir()
            db = connect(root / "test.sqlite")
            db.execute("INSERT INTO projects(name, input_dir, work_dir) VALUES(?, ?, '')", ("Minecraft", str(minecraft)))
            project_id = int(db.execute("SELECT id FROM projects WHERE name = 'Minecraft'").fetchone()[0])
            db.execute(
                """INSERT INTO videos(project_id, path, sha256, size_bytes, duration, fps, width, height, video_codec, audio_codec)
                VALUES(?, ?, 'test', 1, 1, 60, 1920, 1080, 'h264', 'aac')""",
                (project_id, str(minecraft / "recording.mp4")),
            )
            video_id = int(db.execute("SELECT id FROM videos").fetchone()[0])
            try:
                self.assertEqual([minecraft], video_source_roots(db, {"paths": {"sources": [str(root / "legacy")]}} , video_id))
            finally:
                db.close()

    def test_scan_project_media_adds_new_videos_from_folder(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            media.mkdir()
            video = media / "new.mp4"
            video.write_bytes(b"fake video")
            db = connect(root / "test.sqlite")
            config = {"paths": {"ignore_dirs": [], "ffprobe": "ffprobe.exe", "export_json": str(root / "out.json")}}

            def fake_media_info(_ffprobe, path):
                return {
                    "path": str(path.resolve()),
                    "sha256": path.name,
                    "size_bytes": path.stat().st_size,
                    "duration": 12.0,
                    "fps": 60.0,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "av1",
                    "audio_codec": "aac",
                    "audio_channels": 2,
                }

            try:
                with patch("bf_highlight.review.app.media_info", side_effect=fake_media_info):
                    result = scan_project_media(db, config, 1, [media])

                row = db.execute("SELECT path, project_id FROM videos").fetchone()
                self.assertEqual(1, result["added"])
                self.assertEqual(1, result["seen"])
                self.assertEqual(str(video.resolve()), row["path"])
                self.assertEqual(1, row["project_id"])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
