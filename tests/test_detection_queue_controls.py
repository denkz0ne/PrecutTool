import logging
import os
import unittest
import time
from pathlib import Path
from threading import Event
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import connect, upsert_video
from bf_highlight.review.app import create_app


class DetectionQueueControlTests(unittest.TestCase):
    def test_queue_pause_and_resume_are_authenticated_and_report_state(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        headers = {"Authorization": "Bearer test-only-token"}
                        self.assertEqual(401, client.get("/api/detections/status").status_code)
                        self.assertFalse(client.get("/api/detections/status", headers=headers).json()["paused"])
                        paused = client.post("/api/detections/pause", headers=headers)
                        self.assertEqual(200, paused.status_code)
                        self.assertTrue(paused.json()["paused"])
                        self.assertTrue(client.get("/api/detections/status", headers=headers).json()["paused"])
                        resumed = client.post("/api/detections/resume", headers=headers)
                        self.assertEqual(200, resumed.status_code)
                        self.assertFalse(resumed.json()["paused"])
                        self.assertFalse(client.get("/api/detections/status", headers=headers).json()["paused"])
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_paused_queue_keeps_a_new_detection_waiting_until_resumed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            started = Event()
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with patch("bf_highlight.review.app.detect_video_events", side_effect=lambda *args, **kwargs: (started.set() or {"events": 0, "clips": 0})):
                        with TestClient(create_app(config)) as client:
                            headers = {"Authorization": "Bearer test-only-token"}
                            db = connect(Path(config["paths"]["database"]))
                            video_id = upsert_video(db, {"path": str(root / "source.mp4"), "sha256": "synthetic", "size_bytes": 1, "duration": 30, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                            db.close()
                            client.post("/api/detections/pause", headers=headers)
                            queued = client.post(f"/api/videos/{video_id}/detect", headers=headers)
                            self.assertEqual(200, queued.status_code)
                            time.sleep(.1)
                            self.assertFalse(started.is_set())
                            self.assertEqual("queued", client.get("/api/detections", headers=headers).json()[str(video_id)]["state"])
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_pausing_allows_active_video_to_finish_and_holds_the_next(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            started, release, finished = Event(), Event(), Event()
            detected = []

            def slow_detection(*args, **kwargs):
                detected.append("active")
                started.set()
                release.wait(timeout=5)
                finished.set()
                return {"events": 0, "clips": 0}

            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with patch("bf_highlight.review.app.detect_video_events", side_effect=slow_detection):
                        with TestClient(create_app(config)) as client:
                            headers = {"Authorization": "Bearer test-only-token"}
                            db = connect(Path(config["paths"]["database"]))
                            ids = [upsert_video(db, {"path": str(root / f"{n}.mp4"), "sha256": f"synthetic-{n}", "size_bytes": 1, "duration": 30, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2}) for n in (1, 2)]
                            db.close()
                            self.assertEqual(200, client.post(f"/api/videos/{ids[0]}/detect", headers=headers).status_code)
                            self.assertTrue(started.wait(timeout=2))
                            client.post("/api/detections/pause", headers=headers)
                            self.assertEqual(200, client.post(f"/api/videos/{ids[1]}/detect", headers=headers).status_code)
                            release.set()
                            self.assertTrue(finished.wait(timeout=2))
                            time.sleep(.1)
                            states = client.get("/api/detections", headers=headers).json()
                            self.assertEqual("complete", states[str(ids[0])]["state"])
                            self.assertEqual("queued", states[str(ids[1])]["state"])
                            self.assertEqual(["active"], detected)
            finally:
                release.set()
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
