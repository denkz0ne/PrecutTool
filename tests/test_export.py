import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bf_highlight.db import add_highlight, connect, mark_highlights_used, replace_highlights, set_video_review_status, upsert_video
from bf_highlight.export import export_vegas


class ExportTests(unittest.TestCase):
    def test_hfr_clip_slow_motion_preserves_frames_for_30_and_60_fps_projects(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "slowmo.sqlite")
            try:
                video_id = upsert_video(db, {"path": str(root / "hfr.mp4"), "sha256": "hfr", "size_bytes": 10, "duration": 60, "fps": 120, "width": 1920, "height": 1080, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                clip_id = add_highlight(db, video_id, 10, 20, "HFR", status="selected", tags="kill")
                db.execute("UPDATE highlights SET kills_json=? WHERE id=?", (json.dumps([{"time": 12, "type": "headshot"}]), clip_id))
                db.commit()
                for fps, expected_rate, expected_duration in ((30, 0.25, 40), (60, 0.5, 20)):
                    target = root / f"{fps}.json"
                    export_vegas(db, target, highlight_ids=[clip_id], project_settings={"vegas_fps": fps, "slow_motion_high_fps": True})
                    clip = json.loads(target.read_text(encoding="utf-8"))["clips"][0]
                    self.assertEqual(expected_rate, clip["playback_rate"])
                    self.assertEqual(expected_duration, clip["timeline_end"] - clip["timeline_start"])
                    self.assertEqual(2 / expected_rate, clip["event_markers"][0]["timeline_time"])
                    self.assertTrue(clip["mute_slow_motion_audio"])
            finally:
                db.close()

    def test_vegas_export_applies_validated_canvas_settings(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(root / "source.mp4"), "sha256": "canvas-settings", "size_bytes": 123,
                    "duration": 30.0, "fps": 60.0, "width": 1920, "height": 1080,
                    "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2,
                })
                from bf_highlight.db import add_highlight
                clip_id = add_highlight(db, video_id, 1.0, 5.0, status="candidate")
                output = root / "vegas.json"
                self.assertEqual(1, export_vegas(db, output, project_id=1, highlight_ids=[clip_id], project_settings={"vegas_width":720,"vegas_height":1280,"vegas_fps":30.0}))
                project = json.loads(output.read_text(encoding="utf-8"))["project"]
                self.assertEqual({"width":720,"height":1280,"fps":30.0,"layout":"vertical_blur_square"}, project)
            finally:
                db.close()

    def test_vegas_export_omits_kill_death_occurrences_but_preserves_other_markers(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(root / "source.mp4"), "sha256": "markers", "size_bytes": 123,
                    "duration": 100.0, "fps": 60.0, "width": 1920, "height": 1080,
                    "video_codec": "av1", "audio_codec": "aac", "audio_channels": 2,
                })
                set_video_review_status(db, video_id, "done")
                replace_highlights(db, video_id, [{
                    "start": 10.0, "end": 20.0, "category": "kill", "status": "selected", "confidence": 0.9,
                    "kills": [{"time": 11.25, "type": "KiLl", "tags": ["headshot"], "confidence": 0.8}, {"time": 11.25, "type": "headshot", "confidence": 0.9}, {"time": 18.5, "event_type": "DEATH", "confidence": 0.7}, {"time": 19, "type": "first_blood", "confidence": 0.8}],
                }])
                output = root / "vegas.json"
                original = db.execute('SELECT kills_json FROM highlights WHERE video_id=?', (video_id,)).fetchone()['kills_json']
                self.assertEqual(1, export_vegas(db, output, project_settings={'marker_labels': {'KiLl': 'Kill + Headshot', 'headshot': 'HS'}}))
                clip = json.loads(output.read_text(encoding="utf-8"))["clips"][0]
                self.assertEqual([(11.25, 1.25, "headshot"), (19, 9, "first_blood")], [(m["source_time"], m["timeline_time"], m["type"]) for m in clip["event_markers"]])
                self.assertEqual('HS', clip['event_markers'][0]['label'])
                self.assertEqual(json.loads(original), clip['kills'])
                self.assertEqual(original, db.execute('SELECT kills_json FROM highlights WHERE video_id=?', (video_id,)).fetchone()['kills_json'])
            finally:
                db.close()

    def test_export_vegas_overlaps_adjacent_clips_by_one_second(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = connect(tmp_path / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(tmp_path / "source.mp4"),
                    "sha256": "crossfade",
                    "size_bytes": 123,
                    "duration": 100.0,
                    "fps": 60.0,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "av1",
                    "audio_codec": "aac",
                    "audio_channels": 2,
                })
                set_video_review_status(db, video_id, "done")
                replace_highlights(db, video_id, [
                    {"start": 10.0, "end": 15.0, "category": "kill", "status": "selected", "confidence": 0.9, "kills": []},
                    {"start": 20.0, "end": 24.0, "category": "kill", "status": "selected", "confidence": 0.9, "kills": []},
                ])

                out = tmp_path / "vegas.json"
                self.assertEqual(2, export_vegas(db, out))
                clips = json.loads(out.read_text(encoding="utf-8"))["clips"]

                self.assertEqual([0.0, 4.0], [clip["timeline_start"] for clip in clips])
                self.assertEqual([5.0, 8.0], [clip["timeline_end"] for clip in clips])
            finally:
                db.close()

    def test_export_vegas_only_uses_selected_clips_from_done_videos(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = connect(tmp_path / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(tmp_path / "source.mp4"),
                    "sha256": "abc",
                    "size_bytes": 123,
                    "duration": 100.0,
                    "fps": 60.0,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "av1",
                    "audio_codec": "aac",
                    "audio_channels": 2,
                })
                set_video_review_status(db, video_id, "done")
                replace_highlights(db, video_id, [
                    {"start": 10.0, "end": 15.0, "category": "hunt", "status": "candidate", "confidence": 0.9, "kills": [{"time": 13.0, "type": "kill"}]},
                    {"start": 40.0, "end": 44.0, "category": "encounter", "status": "selected", "confidence": 0.6, "kills": [{"time": 42.0, "type": "kill"}]},
                ])

                out = tmp_path / "vegas.json"
                count = export_vegas(db, out)
                payload = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(count, 1)
                self.assertEqual({"width": 1080, "height": 1920, "fps": 60.0, "layout": "vertical_blur_square"}, payload["project"])
                self.assertEqual(payload["clips"][0]["source_in"], 40.0)
                self.assertEqual(payload["clips"][0]["timeline_start"], 0.0)
                self.assertEqual(payload["clips"][0]["layout"], "vertical_blur_square")
                self.assertEqual(payload["clips"][0]["source_width"], 1920)
                self.assertEqual(payload["clips"][0]["source_height"], 1080)
            finally:
                db.close()

    def test_export_vegas_skips_selected_clips_until_video_is_done(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = connect(tmp_path / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(tmp_path / "source.mp4"),
                    "sha256": "abc",
                    "size_bytes": 123,
                    "duration": 100.0,
                    "fps": 60.0,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "av1",
                    "audio_codec": "aac",
                    "audio_channels": 2,
                })
                replace_highlights(db, video_id, [
                    {"start": 10.0, "end": 15.0, "category": "hunt", "status": "selected", "confidence": 0.9, "kills": []},
                ])

                out = tmp_path / "vegas.json"
                count = export_vegas(db, out)
                payload = json.loads(out.read_text(encoding="utf-8"))
                status = db.execute("SELECT status FROM highlights WHERE video_id = ?", (video_id,)).fetchone()["status"]
                self.assertEqual(0, count)
                self.assertEqual([], payload["clips"])
                self.assertEqual("selected", status)
            finally:
                db.close()

    def test_export_vegas_uses_exact_clip_ids_without_status_or_done_filter(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = connect(tmp_path / "test.sqlite")
            try:
                video_id = upsert_video(db, {
                    "path": str(tmp_path / "source.mp4"),
                    "sha256": "explicit-export",
                    "size_bytes": 123,
                    "duration": 100.0,
                    "fps": 60.0,
                    "width": 1920,
                    "height": 1080,
                    "video_codec": "av1",
                    "audio_codec": "aac",
                    "audio_channels": 2,
                })
                replace_highlights(db, video_id, [
                    {"start": 10.0, "end": 15.0, "category": "kill", "status": "draft", "confidence": 0.9, "kills": []},
                    {"start": 40.0, "end": 44.0, "category": "kill", "status": "candidate", "confidence": 0.6, "kills": []},
                ])
                rows = db.execute("SELECT id FROM highlights WHERE video_id = ? ORDER BY start", (video_id,)).fetchall()
                exported_id, untouched_id = (int(row["id"]) for row in rows)

                out = tmp_path / "vegas.json"
                count = export_vegas(db, out, highlight_ids=[exported_id])
                payload = json.loads(out.read_text(encoding="utf-8"))

                self.assertEqual(1, count)
                self.assertEqual([10.0], [clip["source_in"] for clip in payload["clips"]])
                self.assertEqual(1, mark_highlights_used(db, [exported_id]))
                statuses = {
                    int(row["id"]): row["status"]
                    for row in db.execute("SELECT id, status FROM highlights WHERE id IN (?, ?)", (exported_id, untouched_id))
                }
                self.assertEqual("used", statuses[exported_id])
                self.assertEqual("candidate", statuses[untouched_id])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
