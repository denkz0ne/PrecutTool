import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.db import connect
from bf_highlight.review.app import enqueue_detection_job, project_scan_sources, scan_project_media, video_source_roots
import queue
import threading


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

                row = db.execute("SELECT id, path, project_id FROM videos").fetchone()
                self.assertEqual(1, result["added"])
                self.assertEqual(1, result["seen"])
                self.assertEqual(str(video.resolve()), row["path"])
                self.assertEqual(1, row["project_id"])
                self.assertEqual([row["id"]], result["new_video_ids"])
                repeated = scan_project_media(db, config, 1, [media])
                self.assertEqual(0, repeated["added"])
                self.assertEqual([], repeated["new_video_ids"])

                alias = media / "same-content.mp4"
                alias.write_bytes(video.read_bytes())
                with patch("bf_highlight.review.app.media_info", return_value={
                    **fake_media_info(None, video), "path": str(alias.resolve()),
                }) as probe:
                    duplicate = scan_project_media(db, config, 1, [media])
                self.assertEqual(1, probe.call_count)
                self.assertEqual(2, duplicate["existing"])
                self.assertEqual(0, duplicate["added"])
                self.assertEqual([], duplicate["new_video_ids"])
            finally:
                db.close()

    def test_detection_queue_is_idempotent_and_reports_position(self):
        jobs = queue.Queue()
        states = {}
        modes = {}
        lock = threading.Lock()
        self.assertEqual({"queued": True, "position": 1}, enqueue_detection_job(11, jobs, states, lock, mode="proposal", modes=modes))
        self.assertEqual({"queued": True, "position": 2}, enqueue_detection_job(12, jobs, states, lock, modes=modes))
        self.assertEqual({"queued": False, "position": 1}, enqueue_detection_job(11, jobs, states, lock, modes=modes))
        self.assertEqual([11, 12], list(jobs.queue))
        self.assertEqual("proposal", modes[11])

    def test_detection_job_is_persisted_before_worker_can_dequeue_it(self):
        jobs = queue.Queue()
        states = {}
        lock = threading.Lock()
        callback_observations = []
        result = enqueue_detection_job(23, jobs, states, lock, on_enqueue=lambda: callback_observations.append(list(jobs.queue)))
        self.assertEqual({"queued": True, "position": 1}, result)
        self.assertEqual([[]], callback_observations)
        self.assertEqual([23], list(jobs.queue))

    def test_scan_defers_a_video_that_changes_while_being_probed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            media.mkdir()
            video = media / "writing.mp4"
            video.write_bytes(b"partial")
            db = connect(root / "test.sqlite")
            config = {"paths": {"ignore_dirs": [], "ffprobe": "ffprobe.exe"}}

            def fake_media_info(_ffprobe, path):
                path.write_bytes(b"complete file")
                return {"path": str(path.resolve()), "sha256": "partial", "size_bytes": 7, "duration": 1.0, "fps": 60, "width": 2, "height": 2, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2}

            try:
                with patch("bf_highlight.review.app.media_info", side_effect=fake_media_info):
                    result = scan_project_media(db, config, 1, [media])
                self.assertEqual(1, result["deferred"])
                self.assertEqual(0, result["added"])
                self.assertEqual(0, db.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
