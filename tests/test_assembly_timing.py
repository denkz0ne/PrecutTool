import unittest
from fractions import Fraction

from bf_highlight.assembly_timing import AssemblyClip, plan_timing


def clip(highlight_id, fps, duration=Fraction(10), preserve_frames=False):
    return AssemblyClip(highlight_id, Fraction(2), Fraction(2) + duration, fps, preserve_frames)


class AssemblyTimingTests(unittest.TestCase):
    def test_auto_fps_uses_lowest_and_preserves_play_time_and_order(self):
        plan = plan_timing([clip(3, Fraction(120)), clip(1, Fraction(30)), clip(2, Fraction(60))])
        self.assertEqual(plan.fps, 30)
        self.assertEqual([timing.clip.highlight_id for timing in plan.clips], [3, 1, 2])
        self.assertEqual([timing.playback_rate for timing in plan.clips], [1, 1, 1])
        self.assertEqual([(t.first_frame, t.end_frame) for t in plan.clips], [(0, 300), (300, 600), (600, 900)])

    def test_explicit_retime_and_output_override(self):
        fast = clip(1, Fraction(120), preserve_frames=True)
        self.assertEqual(plan_timing([fast], Fraction(30)).clips[0].end_frame, 1200)
        result = plan_timing([fast], Fraction(60)).clips[0]
        self.assertEqual(result.playback_rate, Fraction(1, 2))
        self.assertEqual(result.end_frame, 1200)

    def test_fractional_rate_and_many_cuts_do_not_accumulate_drift(self):
        rate = Fraction(30000, 1001)
        plan = plan_timing([clip(i, rate if i == 1 else Fraction(30), Fraction(1)) for i in range(1, 1002)])
        self.assertEqual(plan.fps, rate)
        self.assertEqual(plan.clips[-1].end_frame, 30000)
        self.assertTrue(all(left.end_frame == right.first_frame for left, right in zip(plan.clips, plan.clips[1:])))

    def test_rejects_empty_duplicate_and_subframe_clips(self):
        for clips in ([], [clip(1, Fraction(30))] * 2, [clip(1, Fraction(30), Fraction(1, 1000))]):
            with self.subTest(clips=clips), self.assertRaises(ValueError):
                plan_timing(clips)

    def test_unknown_rate_requires_override_and_disallows_preserve_frames(self):
        unknown = clip(1, None)
        with self.assertRaisesRegex(ValueError, "unknown frame rate"):
            plan_timing([unknown])
        self.assertEqual(plan_timing([unknown], Fraction(60)).clips[0].end_frame, 600)
        with self.assertRaisesRegex(ValueError, "known source FPS"):
            plan_timing([clip(1, None, preserve_frames=True)], Fraction(60))
