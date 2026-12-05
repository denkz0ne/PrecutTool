import base64
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bf_highlight.vegas_bridge import default_veg_output_path, launch_vegas_bridge, write_vegas_manifest


class VegasBridgeTests(unittest.TestCase):
    def test_legacy_manifest_filters_exact_occurrence_type_preserves_clip_and_input(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            json_path = root / 'legacy.json'
            original_veg = root / 'original.veg'
            original_veg.write_bytes(b'existing project untouched')
            markers = [
                {'type': 'KiLl', 'label': 'Kill + Headshot'},
                {'type': 'DEATH', 'label': 'Custom death'},
                {'type': 'headshot', 'label': 'kill'},
                {'type': 'bot_kill'},
                {'type': 'killstreak'},
                {'type': 'first_blood'},
            ]
            payload = {'clips': [{'source': 'synthetic.mp4', 'category': 'KILL', 'source_in': 10, 'source_out': 20, 'timeline_start': 0, 'timeline_end': 10, 'event_markers': markers}]}
            json_path.write_text(json.dumps(payload), encoding='utf-8')
            before = json_path.read_bytes()
            rows = write_vegas_manifest(json_path).read_text(encoding='utf-8').splitlines()
            marker_rows = [row.split('\t') for row in rows if row.startswith('MARKER\t')]
            self.assertEqual(['headshot', 'bot_kill', 'killstreak', 'first_blood'], [base64.b64decode(row[4]).decode() for row in marker_rows])
            self.assertEqual('kill', base64.b64decode(marker_rows[0][6]).decode())
            self.assertEqual(1, sum(row.startswith('CLIP\t') for row in rows))
            self.assertEqual(before, json_path.read_bytes())
            self.assertEqual(b'existing project untouched', original_veg.read_bytes())

    def test_wait_reports_script_failure_instead_of_launch_success(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "clips.json"
            manifest.write_text(json.dumps({"clips": []}))

            def launch(command, env):
                Path(env["BF_VEGAS_RESULT"]).write_text("ERROR\nImport failed")

            with patch("bf_highlight.vegas_bridge.find_vegas_executable", return_value="vegas210.exe"), patch("bf_highlight.vegas_bridge.subprocess.Popen", side_effect=launch):
                with self.assertRaisesRegex(RuntimeError, "Import failed"):
                    launch_vegas_bridge(manifest, root / "cut.veg", root / "bridge.cs", wait=True)

    def test_wait_requires_saved_project(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "clips.json"
            manifest.write_text(json.dumps({"clips": []}))
            output = root / "cut.veg"

            def launch(command, env):
                output.write_bytes(b"saved project")
                Path(env["BF_VEGAS_RESULT"]).write_text("OK", encoding="utf-8-sig")

            with patch("bf_highlight.vegas_bridge.find_vegas_executable", return_value="vegas210.exe"), patch("bf_highlight.vegas_bridge.subprocess.Popen", side_effect=launch):
                command = launch_vegas_bridge(manifest, output, root / "bridge.cs", wait=True)
            self.assertEqual("vegas210.exe", command[0])

    def test_default_veg_output_path_uses_project_export_folder(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = default_veg_output_path(root, "BlockFront Main", "exports")
            self.assertEqual(root / "exports" / "BlockFront_Main.veg", output)

    def test_launch_vegas_bridge_passes_named_script_arguments(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            vegas = root / "vegas210.exe"
            script = root / "BuildBlockFrontProject.cs"
            json_path = root / "data" / "vegas.json"
            output = root / "exports" / "cut.veg"
            vegas.write_text("", encoding="utf-8")
            script.write_text("", encoding="utf-8")
            json_path.parent.mkdir()
            json_path.write_text(json.dumps({"project": {"width": 1080, "height": 1920, "fps": 60.0, "layout": "vertical_blur_square"}, "clips": []}), encoding="utf-8")

            with patch("bf_highlight.vegas_bridge.find_vegas_executable", return_value=str(vegas)), patch("bf_highlight.vegas_bridge.subprocess.Popen") as popen:
                command = launch_vegas_bridge(json_path, output, script)

            self.assertEqual([
                str(vegas),
                "-SCRIPT",
                str(script),
            ], command)
            popen.assert_called_once()
            _, kwargs = popen.call_args
            self.assertEqual(str(output), kwargs["env"]["BF_VEGAS_OUTPUT"])
            self.assertTrue(kwargs["env"]["BF_VEGAS_MANIFEST"].endswith(".vegas_manifest.tsv"))
            self.assertEqual(os.environ.get("PATH"), kwargs["env"].get("PATH"))

    def test_write_vegas_manifest_encodes_project_and_clip_rows(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            json_path = root / "vegas.json"
            json_path.write_text(json.dumps({
                "project": {"width": 1080, "height": 1920, "fps": 60.0, "layout": "vertical_blur_square"},
                "clips": [{
                    "source": r"C:\video one.mp4",
                    "source_in": 1.25,
                    "source_out": 3.5,
                    "timeline_start": 0.0,
                    "timeline_end": 2.25,
                    "category": "HIGHLIGHT",
                    "status": "selected",
                    "tags": "HS, kill",
                    "notes": "",
                    "source_width": 1920,
                    "source_height": 1080,
                    "source_fps": 60.0,
                    "audio_channels": 2,
                    "layout": "vertical_blur_square",
                    "event_markers": [{"source_time": 1.5, "timeline_time": 0.25, "type": "headshot"}],
                }],
            }), encoding="utf-8")

            manifest = write_vegas_manifest(json_path)
            rows = manifest.read_text(encoding="utf-8").splitlines()

            self.assertEqual("PROJECT\t1080\t1920\t60.0\tdmVydGljYWxfYmx1cl9zcXVhcmU=", rows[0])
            clip_parts = rows[1].split("\t")
            self.assertEqual("CLIP", clip_parts[0])
            self.assertEqual(r"C:\video one.mp4", base64.b64decode(clip_parts[1]).decode("utf-8"))
            marker_parts = rows[2].split("\t")
            self.assertEqual(["MARKER", "0", "0.25", "1.5"], marker_parts[:4])
            self.assertEqual("headshot", base64.b64decode(marker_parts[4]).decode("utf-8"))


    def test_vegas_script_avoids_hashset_unavailable_to_script_host(self):
        script_path = Path(__file__).parents[1] / "scripts" / "BuildBlockFrontProject.cs"
        script = script_path.read_text(encoding="utf-8")

        self.assertIn("using System.Collections.Generic;", script)
        self.assertNotIn("HashSet<", script)
        self.assertIn("var usedSlots = new List<int>();", script)
        self.assertIn("usedSlots.Contains(slot)", script)


if __name__ == "__main__":
    unittest.main()
