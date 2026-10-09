import unittest

from bf_highlight.engagement import make_highlights


class EngagementTests(unittest.TestCase):
    def test_ignored_bot_kill_does_not_create_clip_and_real_event_keeps_legacy_padding(self):
        config = {}
        events = [
            {"video_id": 1, "timestamp": 2.0, "event_type": "bot_kill", "confidence": 0.7, "signals": {"tags": ["kill", "bot"]}},
            {"video_id": 1, "timestamp": 25.5, "event_type": "kill", "confidence": 0.9, "signals": {"tags": ["kill", "headshot"]}},
        ]
        highlights = make_highlights(1, 60.0, events, config)
        self.assertEqual(1, len(highlights))
        self.assertEqual((15.5, 28.5), (highlights[0]["start"], highlights[0]["end"]))
        self.assertEqual("draft", highlights[0]["status"])
        self.assertEqual("kill, headshot", highlights[0]["tags"])

    def test_overlapping_windows_merge_and_keep_all_event_markers(self):
        events = [
            {"timestamp": 20.0, "event_type": "kill", "confidence": 0.8, "signals": {"tags": ["kill"]}},
            {"timestamp": 31.0, "event_type": "headshot", "confidence": 0.9, "signals": {"tags": ["headshot"]}},
            {"timestamp": 42.0, "event_type": "kill", "confidence": 0.7, "signals": {"tags": ["kill"]}},
        ]
        highlights = make_highlights(1, 60.0, events, {})
        self.assertEqual(1, len(highlights))
        self.assertEqual((10.0, 45.0), (highlights[0]["start"], highlights[0]["end"]))
        self.assertEqual([20.0, 31.0, 42.0], [marker["time"] for marker in highlights[0]["kills"]])
        self.assertEqual("kill, headshot", highlights[0]["tags"])

    def test_kill_postroll_is_clamped_to_video_end(self):
        highlights = make_highlights(1, 30.0, [{"video_id": 1, "timestamp": 29.0, "event_type": "kill", "confidence": 0.8, "signals": {"tags": ["kill"]}}], {})
        self.assertEqual((19.0, 30.0), (highlights[0]["start"], highlights[0]["end"]))

    def test_death_creates_a_separate_draft_death_clip(self):
        highlights = make_highlights(1, 60.0, [{"video_id": 1, "timestamp": 18.0, "event_type": "death", "confidence": 0.8, "signals": {"tags": ["death"]}}], {})
        self.assertEqual((8.0, 21.0), (highlights[0]["start"], highlights[0]["end"]))
        self.assertEqual("DEATH", highlights[0]["category"])
        self.assertEqual("death", highlights[0]["tags"])

    def test_general_score_event_creates_an_event_clip(self):
        highlights = make_highlights(1, 60.0, [{"video_id": 1, "timestamp": 18.0, "event_type": "score_event", "confidence": 0.8, "signals": {"tags": ["assist"]}}], {})
        self.assertEqual("EVENT", highlights[0]["category"])
        self.assertEqual("assist", highlights[0]["tags"])

    def test_unknown_ocr_event_does_not_create_clip(self):
        highlights = make_highlights(1, 60.0, [{"timestamp": 18.0, "event_type": "unknown", "confidence": 0.8, "signals": {"tags": ["unknown"]}}], {})
        self.assertEqual([], highlights)


if __name__ == "__main__":
    unittest.main()
