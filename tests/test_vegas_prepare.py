import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.vegas_prepare import prepare_vegas_media


class VegasPrepareTests(unittest.TestCase):
    def test_prepare_vegas_media_rewrites_clips_to_h264_segments(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source av1.mp4"
            source.write_text("fake", encoding="utf-8")
            payload = {
                "project": {"width": 1080, "height": 1920, "fps": 60.0, "layout": "vertical_blur_square"},
                "clips": [{
                    "source": str(source),
                    "source_in": 10.25,
                    "source_out": 12.75,
                    "timeline_start": 0.0,
                    "timeline_end": 2.5,
                    "category": "HIGHLIGHT",
                    "status": "selected",
                    "tags": "HS",
                    "notes": "",
                    "source_width": 1920,
                    "source_height": 1080,
                    "source_fps": 60.0,
                    "audio_channels": 2,
                    "layout": "vertical_blur_square",
                }],
            }
            json_path = root / "vegas.json"
            json_path.write_text(json.dumps(payload), encoding="utf-8")

            def render(command, **kwargs):
                Path(command[-1]).write_bytes(b"prepared media")

            with patch("bf_highlight.vegas_prepare.probe_media", return_value={"streams": [{"codec_type": "video", "codec_name": "av1"}]}), patch("bf_highlight.vegas_prepare.subprocess.run", side_effect=render) as run:
                prepared_path = prepare_vegas_media(root / "ffmpeg.exe", json_path, root / "vegas_media")

            prepared = json.loads(prepared_path.read_text(encoding="utf-8"))
            clip = prepared["clips"][0]
            self.assertTrue(clip["source"].endswith(".mp4"))
            self.assertIn("vegas_media", clip["source"])
            self.assertEqual(0.0, clip["source_in"])
            self.assertEqual(2.5, clip["source_out"])
            self.assertEqual(0.0, clip["timeline_start"])
            self.assertEqual(2.5, clip["timeline_end"])
            command = run.call_args.args[0]
            self.assertIn("-c:v", command)
            self.assertIn("libx264", command)
            self.assertIn("-c:a", command)
            self.assertIn("aac", command)
            self.assertIn("av1_cuvid", command[:command.index("-i")])

    def test_failed_render_preserves_existing_export(self):
        import subprocess
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.touch()
            media = root / "media"
            media.mkdir()
            previous = media / "clip_0001.mp4"
            previous.write_bytes(b"existing export")
            manifest = root / "clips.json"
            manifest.write_text(json.dumps({"clips": [{"source": str(source), "source_in": 0, "source_out": 1}]}))
            with patch("bf_highlight.vegas_prepare.probe_media", return_value={"streams": []}), patch("bf_highlight.vegas_prepare.subprocess.run", side_effect=subprocess.CalledProcessError(1, "ffmpeg")):
                with self.assertRaises(subprocess.CalledProcessError):
                    prepare_vegas_media(root / "ffmpeg.exe", manifest, media)
            self.assertEqual(b"existing export", previous.read_bytes())


if __name__ == "__main__":
    unittest.main()
