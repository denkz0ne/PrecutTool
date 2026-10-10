import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from bf_highlight.detection import reward_text_delta, scan_video, score_hud_geometry


class ScoreHudGeometryTests(unittest.TestCase):
    def test_reward_crop_uses_source_resolution_coordinates(self):
        self.assertEqual((596, 80, 248, 184), score_hud_geometry(854, 480, [0.70, 0.17, 0.29, 0.38]))

    def test_colored_reward_text_changes_without_camera_motion(self):
        empty = np.zeros((40, 80, 3), dtype=np.uint8)
        reward = empty.copy()
        reward[10:20, 20:40] = (0, 0, 255)
        self.assertEqual(0.0, reward_text_delta(empty, empty))
        self.assertGreater(reward_text_delta(empty, reward), 0.05)

    def test_scan_keeps_hud_crops_in_bgr_for_the_next_delta(self):
        frames = [(0.0, np.zeros((40, 80, 3), dtype=np.uint8)), (0.5, np.zeros((40, 80, 3), dtype=np.uint8))]
        config = {
            "scan": {"sample_fps": 2, "score_sample_fps": 2},
            "detection": {"score_text_delta_min": 0.0004, "score_text_delta_max": 0.01, "score_ocr_min_gap_seconds": 2, "score_event_min_gap_seconds": 0.75},
        }
        with patch("bf_highlight.detection.iter_score_hud_frames", return_value=iter(frames)):
            self.assertEqual([], scan_video(Path("video.mp4"), 1, config, 1.0, 854, 480, "h264"))


if __name__ == "__main__":
    unittest.main()
