import json
import unittest
from pathlib import Path

from bf_highlight.db import add_highlight, connect, default_project_id, set_review, set_video_review_status, upsert_video
from bf_highlight.export import export_vegas
from bf_highlight.config import PROJECT_RELATIVE_OUTPUTS, project_effective_paths


class ProjectTests(unittest.TestCase):
    def test_projects_with_the_same_relative_paths_are_isolated(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root)}
            for project_id, work_dir in ((1, ""), (2, "other-work")):
                project = {
                    "id": project_id, "work_dir": work_dir, "export_dir": "exports",
                    "vegas_json": "state/selection.json", "vegas_project_path": "edits/linked.veg",
                    "render_dirs": f"renders\n{root / 'absolute-render'}",
                    "settings_json": json.dumps({PROJECT_RELATIVE_OUTPUTS: True}),
                }
                base = root / (work_dir or "data/projects/project_1")
                self.assertEqual({
                    "work_dir": str(base),
                    "export_dir": str(base / "exports"),
                    "vegas_json": str(base / "state" / "selection.json"),
                    "vegas_project_path": str(base / "edits" / "linked.veg"),
                    "render_dirs": [str(base / "renders"), str(root / "absolute-render")],
                }, project_effective_paths(config, project))

    def _video(self, root: Path, name: str = "source.mp4") -> dict:
        return {
            "path": str(root / name),
            "sha256": name,
            "size_bytes": 123,
            "duration": 100.0,
            "fps": 60.0,
            "width": 1920,
            "height": 1080,
            "video_codec": "av1",
            "audio_codec": "aac",
            "audio_channels": 2,
        }

    def test_default_project_exists_and_owns_new_videos(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                project_id = default_project_id(db)
                video_id = upsert_video(db, self._video(root))
                row = db.execute("SELECT project_id FROM videos WHERE id = ?", (video_id,)).fetchone()
                self.assertEqual(project_id, row["project_id"])
            finally:
                db.close()

    def test_clip_statuses_are_limited(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, self._video(root))
                clip_id = add_highlight(db, video_id, 1.0, 2.0, status="candidate", tags="HS sniper")
                set_review(db, clip_id, None, 1.0, 2.0, status="selected", tags="HS kill")
                row = db.execute("SELECT status, tags FROM highlights WHERE id = ?", (clip_id,)).fetchone()
                self.assertEqual("selected", row["status"])
                self.assertEqual("HS kill", row["tags"])
                with self.assertRaises(ValueError):
                    set_review(db, clip_id, None, 1.0, 2.0, status="not-a-status")
                with self.assertRaises(ValueError):
                    set_review(db, clip_id, None, 1.0, 2.0, status="reserve")
            finally:
                db.close()

    def test_vegas_export_uses_selected_without_changing_status(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, self._video(root))
                set_video_review_status(db, video_id, "done")
                add_highlight(db, video_id, 1.0, 2.0, status="candidate")
                add_highlight(db, video_id, 3.0, 4.0, status="selected")
                count = export_vegas(db, root / "vegas.json")
                statuses = [row["status"] for row in db.execute("SELECT status FROM highlights ORDER BY start").fetchall()]
                self.assertEqual(1, count)
                self.assertEqual(["candidate", "selected"], statuses)
            finally:
                db.close()

    def test_undone_video_reopens_as_draft(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video_id = upsert_video(db, self._video(root))
                set_video_review_status(db, video_id, "done")
                set_video_review_status(db, video_id, "in_progress")
                row = db.execute("SELECT review_status FROM videos WHERE id = ?", (video_id,)).fetchone()
                self.assertEqual("in_progress", row["review_status"])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
