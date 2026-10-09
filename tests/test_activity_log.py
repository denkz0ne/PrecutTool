import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bf_highlight.db import add_activity_log, connect, recent_activity_logs


class ActivityLogTests(unittest.TestCase):
    def test_log_keeps_only_the_latest_one_hundred_rows(self):
        with TemporaryDirectory() as tmp:
            db = connect(Path(tmp) / "test.sqlite")
            try:
                for index in range(105):
                    add_activity_log(db, f"event {index}")
                rows = recent_activity_logs(db)
                self.assertEqual(100, len(rows))
                self.assertEqual("event 5", rows[0]["message"])
                self.assertEqual("event 104", rows[-1]["message"])
                self.assertRegex(rows[-1]["created_at"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
