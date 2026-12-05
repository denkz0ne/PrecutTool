import logging
import os
import unittest
import time
from pathlib import Path
from queue import Queue
from threading import Event
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, replace_events, upsert_video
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

    def test_first_completed_video_is_reviewable_while_next_video_is_analyzing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            second_started, release_second, second_finished = Event(), Event(), Event()
            ids = []

            def progressive_detection(db, _config, video_id, **kwargs):
                if video_id == ids[0]:
                    replace_events(db, video_id, [{"timestamp": 12.25, "event_type": "kill", "confidence": 0.95, "signals": {"fixture": "synthetic"}}])
                    add_highlight(db, video_id, 7.25, 16.25, category="KILL")
                    return {"events": 1, "clips": 1}
                second_started.set()
                release_second.wait(timeout=5)
                second_finished.set()
                return {"events": 0, "clips": 0}

            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with patch("bf_highlight.review.app.detect_video_events", side_effect=progressive_detection):
                        with TestClient(create_app(config)) as client:
                            headers = {"Authorization": "Bearer test-only-token"}
                            db = connect(Path(config["paths"]["database"]))
                            ids.extend(upsert_video(db, {"path": str(root / f"{n}.mp4"), "sha256": f"progressive-{n}", "size_bytes": 1, "duration": 30, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2}) for n in (1, 2))
                            db.close()
                            for video_id in ids:
                                self.assertEqual(200, client.post(f"/api/videos/{video_id}/detect", headers=headers).status_code)
                            self.assertTrue(second_started.wait(timeout=2))
                            try:
                                videos = {row["id"]: row for row in client.get("/api/videos", headers=headers).json()}
                                clips = client.get("/api/highlights", headers=headers).json()
                                self.assertEqual(1, videos[ids[0]]["event_count"])
                                self.assertEqual(1, videos[ids[0]]["clip_count"])
                                self.assertEqual(0, videos[ids[1]]["event_count"])
                                self.assertEqual(ids[0], clips[0]["video_id"])
                                self.assertNotEqual("complete", client.get("/api/detections", headers=headers).json()[str(ids[1])]["state"])
                            finally:
                                release_second.set()
                                self.assertTrue(second_finished.wait(timeout=2))
                                for _ in range(40):
                                    if client.get("/api/detections", headers=headers).json()[str(ids[1])]["state"] == "complete":
                                        break
                                    time.sleep(.025)
                                time.sleep(.1)
            finally:
                release_second.set()
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_cancelled_queued_video_can_be_retried_once(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            completed = Event()
            calls = []

            def detector(*args, **kwargs):
                calls.append(True)
                completed.set()
                return {"events": 0, "clips": 0}

            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with patch("bf_highlight.review.app.detect_video_events", side_effect=detector):
                        application = create_app(config)
                        with TestClient(application) as client:
                            headers = {"Authorization": "Bearer test-only-token"}
                            try:
                                db = connect(Path(config["paths"]["database"]))
                                video_id = upsert_video(db, {"path": str(root / "retry.mp4"), "sha256": "retryable", "size_bytes": 1, "duration": 30, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                                db.close()
                                client.post("/api/detections/pause", headers=headers)
                                queued = client.post(f"/api/videos/{video_id}/detect", headers=headers)
                                self.assertEqual("queued", queued.json()["state"])
                                cancelled = client.delete(f"/api/videos/{video_id}/detect", headers=headers)
                                self.assertTrue(cancelled.json()["cancelled"])
                                self.assertEqual("removed", cancelled.json()["state"])
                                retry = client.post(f"/api/videos/{video_id}/detect", headers=headers)
                                self.assertEqual("queued", retry.json()["state"])
                                client.post("/api/detections/resume", headers=headers)
                                self.assertTrue(completed.wait(timeout=2))
                                for _ in range(40):
                                    if client.get("/api/detections", headers=headers).json().get(str(video_id), {}).get("state") == "complete":
                                        break
                                    time.sleep(.025)
                                for _ in range(100):
                                    if application.state.detection_jobs.unfinished_tasks == 0:
                                        break
                                    time.sleep(.025)
                                self.assertEqual(0, application.state.detection_jobs.unfinished_tasks)
                                self.assertEqual(1, len(calls))
                                self.assertEqual("complete", client.get("/api/detections", headers=headers).json()[str(video_id)]["state"])
                            finally:
                                client.post("/api/detections/resume", headers=headers)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_failed_detection_exposes_error_and_can_be_retried(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            second_call = Event()
            calls = []
            initial_queue, retry_queue = Queue(), Queue()

            def tracked_app(jobs):
                with patch("bf_highlight.review.app.queue", SimpleNamespace(Queue=lambda: jobs)):
                    return create_app(config)

            def wait_for_cleanup(jobs):
                with jobs.all_tasks_done:
                    self.assertTrue(jobs.all_tasks_done.wait_for(lambda: jobs.unfinished_tasks == 0, timeout=5))

            def fail_once(*args, **kwargs):
                calls.append(True)
                if len(calls) == 1:
                    raise RuntimeError("synthetic detector failure")
                second_call.set()
                return {"events": 0, "clips": 0}

            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with patch("bf_highlight.review.app.detect_video_events", side_effect=fail_once):
                        with TestClient(tracked_app(initial_queue)) as client:
                            headers = {"Authorization": "Bearer test-only-token"}
                            db = connect(Path(config["paths"]["database"]))
                            video_id = upsert_video(db, {"path": str(root / "failure.mp4"), "sha256": "fail-once", "size_bytes": 1, "duration": 30, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                            db.close()
                            try:
                                client.post(f"/api/videos/{video_id}/detect", headers=headers)
                                for _ in range(80):
                                    state = client.get("/api/detections", headers=headers).json().get(str(video_id), {})
                                    if state.get("state") == "failed":
                                        break
                                    time.sleep(.025)
                                self.assertEqual("failed", state["state"])
                                self.assertEqual("synthetic detector failure", state["error"])
                                error = ""
                                for _ in range(80):
                                    failure_db = connect(Path(config["paths"]["database"]))
                                    try:
                                        error = failure_db.execute("SELECT error FROM detection_jobs WHERE video_id = ?", (video_id,)).fetchone()["error"]
                                    finally:
                                        failure_db.close()
                                    if "synthetic detector failure" in error:
                                        break
                                    time.sleep(.025)
                                self.assertIn("synthetic detector failure", error)
                                wait_for_cleanup(initial_queue)
                                with TestClient(tracked_app(retry_queue)) as restarted_client:
                                    state = restarted_client.get("/api/detections", headers=headers).json().get(str(video_id), {})
                                    self.assertEqual("failed", state["state"])
                                    self.assertEqual("synthetic detector failure", state["error"])
                                    retry = restarted_client.post(f"/api/videos/{video_id}/detect", headers=headers)
                                    self.assertEqual("queued", retry.json()["state"])
                                    self.assertTrue(second_call.wait(timeout=2))
                                    for _ in range(80):
                                        state = restarted_client.get("/api/detections", headers=headers).json().get(str(video_id), {})
                                        if state.get("state") == "complete":
                                            break
                                        time.sleep(.025)
                                    wait_for_cleanup(retry_queue)
                                    self.assertEqual("complete", state["state"])
                                    self.assertEqual("", state["error"])
                                    self.assertEqual(2, len(calls))
                            finally:
                                client.post("/api/detections/resume", headers=headers)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
