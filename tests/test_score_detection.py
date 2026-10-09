import unittest

from bf_highlight.detection import classify_score_event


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
