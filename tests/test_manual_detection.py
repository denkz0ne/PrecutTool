import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.review.app import detect_video_events


class ManualDetectionTests(unittest.TestCase):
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
