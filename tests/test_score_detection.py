import unittest

from bf_highlight.detection import classify_score_event, classify_score_events, dedupe_events


class ScoreDetectionTests(unittest.TestCase):
    def test_kill_text_creates_kill_tags(self):
        event = classify_score_event("+100 KILL  +50 HEADSHOT")
        self.assertEqual("kill", event["event_type"])
        self.assertEqual(["kill", "headshot"], event["tags"])

    def test_bot_kill_is_tagged_as_bot(self):
        event = classify_score_event("+50 BOT KILL")
        self.assertEqual("bot_kill", event["event_type"])
        self.assertEqual(["kill", "bot"], event["tags"])

    def test_blockfront_reward_stack_keeps_headshot_and_long_distance(self):
        event = classify_score_event("+1 Head-shots! +1 Kill(s)! Long Distance Shot! 71m +1 Score")
        self.assertEqual("kill", event["event_type"])
        self.assertEqual(["kill", "headshot", "long distance", "71m", "score"], event["tags"])

    def test_tolerates_the_ocr_errors_seen_in_the_reward_stack(self):
        event = classify_score_event("+1Hesd-shot(e! +1Kill<=> Long Dstonoe Shot! 71n +1 5ooc")
        self.assertEqual("kill", event["event_type"])
        self.assertEqual(["kill", "headshot", "long distance", "71m"], event["tags"])

    def test_death_notification_creates_a_death_event(self):
        event = classify_score_event("+1 Death")
        self.assertEqual("death", event["event_type"])
        self.assertEqual(["death"], event["tags"])

    def test_score_without_kill_is_a_general_score_event(self):
        event = classify_score_event("+100 SCORE")
        self.assertEqual("score_event", event["event_type"])
        self.assertEqual(["score"], event["tags"])

    def test_other_reward_types_are_collected_from_the_reward_stack(self):
        event = classify_score_event("+1 Assist +1 Capture +1 Defend")
        self.assertEqual("score_event", event["event_type"])
        self.assertEqual(["assist", "capture", "defend"], event["tags"])

    def test_atomic_classification_ignores_bot_and_assist_but_keeps_real_events(self):
        self.assertEqual([], classify_score_events("+50 BOT KILL +1 ASSIST"))
        events = classify_score_events("+50 BOT KILL +1 ASSIST +100 KILL +50 HEADSHOT +25 FIRST BLOOD")
        self.assertEqual(["kill", "headshot", "first_blood"], [item["event_type"] for item in events])

    def test_no_scope_is_an_atomic_event(self):
        events = classify_score_events("+50 NO-SCOPE KILL")
        self.assertEqual(["kill", "no_scope"], [item["event_type"] for item in events])

    def test_unknown_score_text_is_diagnostic_only(self):
        events = classify_score_events("+3 MATCH KARMA")
        self.assertEqual(["unknown"], [item["event_type"] for item in events])

    def test_dedupe_does_not_suppress_distinct_adjacent_kills(self):
        events = [
            {"timestamp": 10.0, "event_type": "kill", "confidence": 0.8, "signals": {"score_text": "+100 KILL"}},
            {"timestamp": 10.4, "event_type": "kill", "confidence": 0.8, "signals": {"score_text": "+100 KILL"}},
        ]
        self.assertEqual([10.0, 10.4], [event["timestamp"] for event in dedupe_events(events, min_gap=0.75)])
