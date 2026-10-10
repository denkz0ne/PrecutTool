import unittest

from bf_highlight.cli import build_parser


class DetectionCliTests(unittest.TestCase):
    def test_detect_accepts_verbose_diagnostic_flag(self):
        args = build_parser().parse_args(["detect", "--debug", "--video-id", "4"])
        self.assertTrue(args.debug)
        self.assertEqual(4, args.video_id)


if __name__ == "__main__":
    unittest.main()
