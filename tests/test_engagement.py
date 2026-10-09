import unittest

from bf_highlight.engagement import make_highlights


class EngagementTests(unittest.TestCase):
    def test_every_kill_creates_its_own_fixed_preroll_and_postroll_clip(self):
        config = {}
        events = [
            {"video_id": 1, "timestamp": 2.0, "event_type": "bot_kill", "confidence": 0.7, "signals": {"tags": ["kill", "bot"]}},
            {"video_id": 1, "timestamp": 25.5, "event_type": "kill", "confidence": 0.9, "signals": {"tags": ["kill", "headshot"]}},
        ]
        highlights = make_highlights(1, 60.0, events, config)
        self.assertEqual(2, len(highlights))
        self.assertEqual((0.0, 5.0), (highlights[0]["start"], highlights[0]["end"]))
        self.assertEqual((15.5, 28.5), (highlights[1]["start"], highlights[1]["end"]))
        self.assertEqual("draft", highlights[0]["status"])
        self.assertEqual("kill, bot", highlights[0]["tags"])
        self.assertEqual("kill, headshot", highlights[1]["tags"])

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


if __name__ == "__main__":
    unittest.main()
