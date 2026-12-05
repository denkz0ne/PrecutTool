import json
import tempfile
import unittest
import logging
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from bf_highlight.config import PROJECT_RELATIVE_OUTPUTS
from bf_highlight.db import connect, upsert_video
from bf_highlight.final_renders import list_final_renders, scan_final_renders
from bf_highlight.review.app import create_app


class FinalRenderTests(unittest.TestCase):
    def test_project_render_overrides_inherit_global_settings_and_apply_to_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            captured = {}
            try:
                with patch("bf_highlight.review.app.scan_final_renders", side_effect=lambda db, scan_config, project_id: captured.update(scan_config["final_renders"]) or {"seen": 0, "checking": 0, "ready": 0, "failed": 0}):
                    with TestClient(create_app(config)) as client:
                        body = {"name":"BlockFront", "settings":{"final_render_stability_seconds":5, "final_render_max_depth":4, "vegas_width":720, "vegas_height":1280, "vegas_fps":30}}
                        self.assertEqual(200, client.post("/api/projects/1", json=body).status_code)
                        project = next(project for project in client.get("/api/projects").json() if project["id"] == 1)
                        self.assertEqual(body["settings"], project["settings"])
                        client.post("/api/projects/1/final-renders/refresh")
                        self.assertEqual({"stability_seconds":5.0, "max_depth":4}, captured)
                        body["settings"] = {"final_render_max_depth":99}
                        self.assertEqual(400, client.post("/api/projects/1", json=body).status_code)
                        body["settings"] = {"final_render_stability_seconds":None,"final_render_max_depth":None,"vegas_width":None,"vegas_height":None,"vegas_fps":None}
                        client.post("/api/projects/1", json=body)
                        project = next(project for project in client.get("/api/projects").json() if project["id"] == 1)
                        self.assertEqual({}, project["settings"])
                        client.post("/api/projects/1/final-renders/refresh")
                        self.assertEqual({"stability_seconds":2.0, "max_depth":2}, captured)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_arbitrary_stable_renders_are_candidates_and_registered_sources_are_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            renders = root / "vegas folder"
            renders.mkdir()
            nested = renders / "nested"
            nested.mkdir()
            first, second, source = renders / "totally-random-name.mp4", renders / "final-v7.mov", renders / "camera-source.mp4"
            third = nested / "third-output.mp4"
            for path in (first, second, source, third):
                path.write_bytes(b"test media")
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, {"path": str(source), "sha256": "source", "size_bytes": source.stat().st_size, "duration": 10, "fps": 60, "width": 1920, "height": 1080, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
                db.execute("UPDATE projects SET vegas_project_path=?, render_dirs=? WHERE id=1", (str(renders / "edit.veg"), str(nested)))
                db.commit()
                config = {"paths": {"ffprobe": Path("ffprobe")}}
                self.assertEqual({"seen": 0, "checking": 3, "ready": 0, "failed": 0}, scan_final_renders(db, config, 1, now=100))
                with patch("bf_highlight.final_renders.probe_media", return_value={"format": {"duration": "12"}, "streams": [{"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720}]}):
                    result = scan_final_renders(db, config, 1, now=103)
                self.assertEqual(3, result["ready"])
                candidates = list_final_renders(db, 1)
                self.assertEqual({str(first.resolve()), str(second.resolve()), str(third.resolve())}, {row["path"] for row in candidates})
                self.assertTrue(all(row["state"] == "candidate" and row["duration"] == 12 for row in candidates))
            finally:
                db.close()

    def test_scan_resolves_project_relative_render_and_linked_vegas_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / "work" / folder / "out.mp4" for folder in ("renders", "edit")]
            for media in files:
                media.parent.mkdir(parents=True)
                media.write_bytes(b"fixture")
            db = connect(root / "test.sqlite")
            try:
                db.execute(
                    "UPDATE projects SET work_dir=?, render_dirs=?, vegas_project_path=?, settings_json=? WHERE id=1",
                    ("work", "renders", "edit/project.veg", json.dumps({PROJECT_RELATIVE_OUTPUTS: True})),
                )
                db.commit()
                config = {"_root": str(root), "paths": {"ffprobe": "ffprobe"}}
                result = scan_final_renders(db, config, 1, now=10)
                self.assertEqual(2, result["checking"])
                self.assertEqual({str(media.resolve()) for media in files}, {
                    row["path"] for row in list_final_renders(db, 1)
                })
            finally:
                db.close()

    def test_changed_render_returns_to_stability_check_before_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "renders"
            folder.mkdir()
            media = folder / "out.mp4"
            media.write_bytes(b"first")
            db = connect(root / "test.sqlite")
            try:
                db.execute("UPDATE projects SET render_dirs=? WHERE id=1", (str(folder),))
                db.commit()
                scan_final_renders(db, {"paths": {"ffprobe": Path("ffprobe")}}, 1, now=10)
                media.write_bytes(b"changed and longer")
                with patch("bf_highlight.final_renders.probe_media") as probe:
                    result = scan_final_renders(db, {"paths": {"ffprobe": Path("ffprobe")}}, 1, now=20)
                probe.assert_not_called()
                self.assertEqual(1, result["checking"])
                self.assertEqual("checking", list_final_renders(db, 1)[0]["state"])
            finally:
                db.close()

    def test_confirmed_final_render_is_listed_and_streamed_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "a final.mp4"
            media.write_bytes(b"render bytes")
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            db = connect(Path(config["paths"]["database"]))
            db.execute("INSERT INTO final_renders(project_id, path, state) VALUES(1, ?, 'confirmed')", (str(media),))
            db.commit()
            db.close()
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with TestClient(create_app(config)) as client:
                    rows = client.get("/api/projects/1/final-renders").json()
                    self.assertEqual("confirmed", rows[0]["state"])
                    response = client.get(f"/final-renders/{rows[0]['id']}/media")
                    self.assertEqual(200, response.status_code)
                    self.assertEqual(b"render bytes", response.content)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
