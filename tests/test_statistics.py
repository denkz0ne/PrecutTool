import unittest
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.statistics import project_statistics
from bf_highlight.review.app import create_app


class ProjectStatisticsTests(unittest.TestCase):
    def test_reports_project_video_event_clip_export_and_render_totals(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "stats.sqlite")
            try:
                first = upsert_video(db, {"path": str(root / "one.mp4"), "sha256": "one", "size_bytes": 1, "duration": 60, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                second = upsert_video(db, {"path": str(root / "two.mp4"), "sha256": "two", "size_bytes": 1, "duration": 120, "fps": 30, "width": 320, "height": 180, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                db.execute("UPDATE videos SET review_status='done' WHERE id=?", (first,))
                add_highlight(db, first, 1, 6, category="KILL", status="selected")
                add_highlight(db, first, 10, 18, category="HEADSHOT", status="used")
                add_highlight(db, second, 3, 9, category="KILL", status="candidate")
                db.execute("INSERT INTO events(video_id,timestamp,event_type,confidence,signals_json) VALUES(?,?,?,?,?)", (first, 2, "kill", .9, "{}"))
                db.execute("INSERT INTO events(video_id,timestamp,event_type,confidence,signals_json) VALUES(?,?,?,?,?)", (first, 4, "headshot", .8, "{}"))
                db.execute("INSERT INTO vegas_export_jobs(project_id,project_name,clip_ids_json,manifest_json,veg_path,state,error,created_at) VALUES(1,'Default','[]','{}','one.veg','succeeded','','now')")
                db.execute("INSERT INTO vegas_export_jobs(project_id,project_name,clip_ids_json,manifest_json,veg_path,state,error,created_at) VALUES(1,'Default','[]','{}','two.veg','failed','test','now')")
                db.execute("INSERT INTO final_renders(project_id,path,state) VALUES(1,'final-a.mp4','confirmed')")
                db.execute("INSERT INTO final_renders(project_id,path,state) VALUES(1,'final-b.mp4','candidate')")
                db.commit()

                result = project_statistics(db, 1)

                self.assertEqual({"video_count": 2, "source_seconds": 180.0, "done_videos": 1}, result["videos"])
                self.assertEqual({"kill": 1, "headshot": 1}, result["events"])
                self.assertEqual({"candidate": 1, "selected": 1, "used": 1, "total": 3, "selected_seconds": 5.0}, result["clips"])
                self.assertEqual({"succeeded": 1, "failed": 1, "total": 2}, result["exports"])
                self.assertEqual({"confirmed": 1, "candidate": 1, "total": 2}, result["final_renders"])
            finally:
                db.close()

    def test_missing_project_is_rejected(self):
        with TemporaryDirectory() as tmp:
            db = connect(Path(tmp) / "stats.sqlite")
            try:
                with self.assertRaisesRegex(ValueError, "Project not found"):
                    project_statistics(db, 999)
            finally:
                db.close()

    def test_statistics_are_available_through_the_authenticated_project_api(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "stats.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        response = client.get("/api/projects/1/statistics", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        self.assertEqual({"video_count": 0, "source_seconds": 0.0, "done_videos": 0}, response.json()["videos"])
                        self.assertEqual(0, response.json()["clips"]["total"])
                        self.assertEqual(404, client.get("/api/projects/999/statistics", headers={"Authorization": "Bearer test-only-token"}).status_code)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
