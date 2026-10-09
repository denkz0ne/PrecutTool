import tempfile
import unittest
from pathlib import Path

from bf_highlight.db import connect, get_app_settings, save_app_settings


class SettingsTests(unittest.TestCase):
    def test_settings_defaults_and_values_survive_database_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.sqlite"
            db = connect(path)
            try:
                self.assertTrue(get_app_settings(db)["auto_detect_on_scan"])
                saved = save_app_settings(db, {"auto_detect_on_scan": False, "preview_volume": 0.4})
                self.assertFalse(saved["auto_detect_on_scan"])
                self.assertEqual(0.4, saved["preview_volume"])
            finally:
                db.close()
            db = connect(path)
            try:
                values = get_app_settings(db)
                self.assertFalse(values["auto_detect_on_scan"])
                self.assertEqual(0.4, values["preview_volume"])
                self.assertEqual(2.0, values["final_render_stability_seconds"])
            finally:
                db.close()

    def test_rejects_unknown_or_out_of_range_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp) / "settings.sqlite")
            try:
                for values in ({"auto_detect_on_scan": "false"}, {"preview_volume": 3}, {"final_render_max_depth": 1.5}, {"arbitrary_key": 1}):
                    with self.subTest(values=values), self.assertRaises(ValueError):
                        save_app_settings(db, values)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
