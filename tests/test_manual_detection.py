import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.db import add_highlight, connect, recover_detection_jobs, replace_events, set_detection_job, upsert_video
from bf_highlight.review.app import detect_video_events


class ManualDetectionTests(unittest.TestCase):
    def test_interrupted_detection_job_recovers_after_database_reopen(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite"
            db = connect(db_path)
            video_id = upsert_video(db, {"path": str(Path(tmp) / "source.mp4"), "sha256": "source", "size_bytes": 1, "duration": 30, "fps": 60, "width": 1920, "height": 1080, "video_codec": "av1", "audio_codec": "aac", "audio_channels": 2})
            set_detection_job(db, video_id, "detecting", "proposal")
            db.close()
            db = connect(db_path)
            try:
                self.assertEqual([{"video_id": video_id, "mode": "proposal", "state": "queued", "error": ""}], recover_detection_jobs(db))
                set_detection_job(db, video_id, "proposal_ready", "proposal")
                self.assertEqual([], recover_detection_jobs(db))
            finally:
                db.close()

    def test_detecting_one_video_replaces_only_its_generated_clips(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, {"path": str(root / "source.mp4"), "sha256": "source", "size_bytes": 1, "duration": 30, "fps": 60, "width": 1920, "height": 1080, "video_codec": "av1", "audio_codec": "aac", "audio_channels": 2})
                config = {"paths": {"export_json": str(root / "out.json")}}
                add_highlight(db, video_id, 1.0, 2.0, status="candidate", tags="manual")
                events = [{"video_id": video_id, "timestamp": 12.0, "event_type": "kill", "confidence": 0.9, "signals": {"tags": ["kill", "headshot"]}}]
                with patch("bf_highlight.review.app.scan_video", return_value=events):
                    result = detect_video_events(db, config, video_id)
                clips = db.execute("SELECT start, end, status, tags FROM highlights WHERE video_id = ? ORDER BY start", (video_id,)).fetchall()
                self.assertEqual({"events": 1, "clips": 1}, result)
                self.assertEqual((1.0, 2.0, "candidate", "manual"), tuple(clips[0]))
                self.assertEqual((2.0, 15.0, "draft", "kill, headshot"), tuple(clips[1]))
            finally:
                db.close()

    def test_redetect_saves_proposal_without_touching_current_review(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, {"path": str(root / "source.mp4"), "sha256": "source", "size_bytes": 1, "duration": 30, "fps": 60, "width": 1920, "height": 1080, "video_codec": "av1", "audio_codec": "aac", "audio_channels": 2})
                replace_events(db, video_id, [{"timestamp": 8.0, "event_type": "kill", "confidence": 0.8, "signals": {"tags": ["kill"]}}])
                clip_id = add_highlight(db, video_id, 2.0, 7.0, status="selected", tags="hand edited")
                proposed = [{"video_id": video_id, "timestamp": 12.0, "event_type": "headshot", "confidence": 0.9, "signals": {"tags": ["headshot"], "detector_version": "test"}}]
                with patch("bf_highlight.review.app.scan_video", return_value=proposed):
                    result = detect_video_events(db, {"paths": {"export_json": str(root / "out.json")}}, video_id, proposal_only=True)
                self.assertTrue(result["proposal_only"])
                self.assertEqual(1, db.execute("SELECT COUNT(*) FROM events WHERE video_id = ?", (video_id,)).fetchone()[0])
                event = db.execute("SELECT timestamp FROM events WHERE video_id = ?", (video_id,)).fetchone()
                self.assertEqual(8.0, event[0])
                clip = db.execute("SELECT start, end, status, tags FROM highlights WHERE id = ?", (clip_id,)).fetchone()
                self.assertEqual((2.0, 7.0, "selected", "hand edited"), tuple(clip))
                proposal = db.execute("SELECT proposed_events_json, proposed_clips_json FROM detection_proposals WHERE id = ?", (result["proposal_id"],)).fetchone()
                self.assertIn('"headshot"', proposal["proposed_events_json"])
                self.assertIn('"start": 2.0', proposal["proposed_clips_json"])
            finally:
                db.close()
