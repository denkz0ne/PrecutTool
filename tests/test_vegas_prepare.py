import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.vegas_prepare import _select_h264_encoder, prepare_vegas_media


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
                    "timeline_end": 5.0,
                    "category": "HIGHLIGHT",
                    "status": "selected",
                    "tags": "HS",
                    "notes": "",
                    "source_width": 1920,
                    "source_height": 1080,
                    "source_fps": 120.0,
                    "playback_rate": 0.5,
                    "mute_slow_motion_audio": True,
                    "audio_channels": 2,
                    "layout": "vertical_blur_square",
                }],
            }
            json_path = root / "vegas.json"
            json_path.write_text(json.dumps(payload), encoding="utf-8")

            def render(command, **kwargs):
                if command[-1] == "-encoders":
                    return unittest.mock.Mock(stdout=" V....D libx264 H.264 encoder\n", returncode=0)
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
            self.assertEqual(5.0, clip["timeline_end"])
            self.assertEqual(0.5, clip["playback_rate"])
            self.assertTrue(clip["mute_slow_motion_audio"])
            command = run.call_args.args[0]
            self.assertIn("-c:v", command)
            self.assertIn("libx264", command)
            self.assertIn("-c:a", command)
            self.assertIn("aac", command)
            self.assertNotIn("av1_cuvid", command)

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

    def test_selects_media_foundation_h264_when_gpl_libx264_is_unavailable(self):
        encoder, options = _select_h264_encoder({"h264_mf", "h264_nvenc"})
        self.assertEqual("h264_mf", encoder)
        self.assertEqual(["-b:v", "12M"], options)

    def test_prepare_uses_media_foundation_without_libx264_only_options(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.write_text("fake", encoding="utf-8")
            manifest = root / "clips.json"
            manifest.write_text(json.dumps({"clips": [{"source": str(source), "source_in": 0, "source_out": 1}]}))

            def render(command, **kwargs):
                if command[-1] == "-encoders":
                    return unittest.mock.Mock(stdout=" V....D h264_mf H.264 via MediaFoundation\n", returncode=0)
                Path(command[-1]).write_bytes(b"prepared media")

            with patch("bf_highlight.vegas_prepare.probe_media", return_value={"streams": []}), patch("bf_highlight.vegas_prepare.subprocess.run", side_effect=render) as run:
                prepare_vegas_media(root / "ffmpeg.exe", manifest, root / "output")
            command = run.call_args.args[0]
            self.assertEqual("h264_mf", command[command.index("-c:v") + 1])
            self.assertEqual("12M", command[command.index("-b:v") + 1])
            self.assertNotIn("-profile:v", command)

    def test_prefers_existing_libx264_configuration_when_available(self):
        encoder, options = _select_h264_encoder({"h264_mf", "libx264"})
        self.assertEqual("libx264", encoder)
        self.assertEqual(["-preset", "veryfast", "-crf", "18", "-profile:v", "high"], options)

    def test_fails_clearly_when_no_supported_h264_encoder_is_available(self):
        with self.assertRaisesRegex(RuntimeError, "libx264 or h264_mf"):
            _select_h264_encoder({"mpeg4"})


if __name__ == "__main__":
    unittest.main()
