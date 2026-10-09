import unittest
import ctypes
from pathlib import Path
from unittest.mock import patch

from bf_highlight.db import add_highlight, connect, set_video_review_status, upsert_video
from bf_highlight.media_delete import SHFILEOPSTRUCTW, assert_video_delete_allowed, send_to_recycle_bin


class VideoDeleteTests(unittest.TestCase):
    def _add_video(self, db, path: Path) -> int:
        return upsert_video(db, {
            "path": str(path),
            "sha256": str(abs(hash(str(path)))),
            "size_bytes": 123,
            "duration": 10.0,
            "fps": 60.0,
            "width": 1920,
            "height": 1080,
            "video_codec": "h264",
            "audio_codec": "aac",
            "audio_channels": 2,
        })

    def test_allows_video_inside_source_without_clips(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video = root / "recordings" / "a.mp4"
                video.parent.mkdir()
                video.write_bytes(b"fake")
                video_id = self._add_video(db, video)

                assert_video_delete_allowed(db, video_id, [root / "recordings"])
            finally:
                db.close()

    def test_allows_video_with_clips(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video = root / "recordings" / "a.mp4"
                video.parent.mkdir()
                video.write_bytes(b"fake")
                video_id = self._add_video(db, video)
                add_highlight(db, video_id, 1.0, 2.0, status="candidate")

                self.assertEqual(video, assert_video_delete_allowed(db, video_id, [root / "recordings"]))
            finally:
                db.close()

    def test_blocks_video_outside_configured_source(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video = root / "other" / "a.mp4"
                video.parent.mkdir()
                video.write_bytes(b"fake")
                video_id = self._add_video(db, video)

                with self.assertRaisesRegex(ValueError, "configured source"):
                    assert_video_delete_allowed(db, video_id, [root / "recordings"])
            finally:
                db.close()

    def test_marks_video_as_done(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = connect(root / "test.sqlite")
            try:
                video = root / "recordings" / "a.mp4"
                video.parent.mkdir()
                video.write_bytes(b"fake")
                video_id = self._add_video(db, video)

                set_video_review_status(db, video_id, "done")

                row = db.execute("SELECT review_status FROM videos WHERE id = ?", (video_id,)).fetchone()
                self.assertEqual("done", row["review_status"])
            finally:
                db.close()

    def test_recycle_bin_shell_operation_uses_windows_bool_layout(self):
        fields = dict(SHFILEOPSTRUCTW._fields_)
        self.assertIs(ctypes.c_int, fields["fAnyOperationsAborted"])

    def test_retries_transient_sharing_violation(self):
        with patch("bf_highlight.media_delete._shell_recycle_bin_operation", side_effect=[(32, 0), (0, 0)]) as operation, patch("bf_highlight.media_delete.time.sleep") as sleep:
            send_to_recycle_bin(Path("C:/recordings/a.mp4"))

        self.assertEqual(2, operation.call_count)
        sleep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
