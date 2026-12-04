import unittest

from bf_highlight.processing_policy import DecodeOptions, Measurement, choose_policy


def trials(threads, seconds, adapter=None, *, matches=True, verified=True, capability=0):
    return Measurement(DecodeOptions(threads, adapter), seconds, matches, verified, capability)


class ProcessingPolicyTests(unittest.TestCase):
    def test_acceleration_is_compared_to_tuned_cpu(self):
        baseline = trials(2, (10, 10, 10))
        cpu = trials(4, (7, 7, 7))
        gpu = trials(2, (6.2, 6.2, 6.2), 0)
        policy = choose_policy(baseline, [cpu, gpu])
        self.assertEqual(policy.options(True), cpu.options)

    def test_eligible_gpu_tie_uses_capability_and_checkbox_forces_cpu(self):
        baseline = trials(2, (10, 10, 10))
        igpu = trials(2, (7, 7, 7), 0)
        dgpu = trials(2, (7.2, 7.2, 7.2), 1, capability=2)
        policy = choose_policy(baseline, [igpu, dgpu])
        self.assertEqual(policy.options(True), dgpu.options)
        self.assertEqual(policy.options(False), baseline.options)

    def test_faster_gpu_wins_when_difference_exceeds_tolerance(self):
        baseline = trials(2, (10, 10, 10))
        igpu = trials(2, (5, 5, 5), 0)
        dgpu = trials(2, (7, 7, 7), 1, capability=2)
        self.assertEqual(choose_policy(baseline, [igpu, dgpu]).options(True), igpu.options)

    def test_noisy_changed_and_unverified_results_are_ineligible(self):
        baseline = trials(2, (10, 10, 10))
        noisy = trials(2, (2, 3, 5), 0)
        altered = trials(2, (3, 3, 3), 1, matches=False)
        unverified = trials(2, (3, 3, 3), 2, verified=False)
        self.assertEqual(choose_policy(baseline, [noisy, altered, unverified]).options(True), baseline.options)
        self.assertEqual(choose_policy(noisy_cpu := trials(2, (5, 10, 20)), [noisy]).options(True), noisy_cpu.options)

    def test_decode_arguments_are_bounded(self):
        self.assertEqual(DecodeOptions().input_flags(), ["-threads", "2", "-filter_threads", "1"])
        self.assertEqual(DecodeOptions(4, 1).input_flags()[-4:], ["-hwaccel", "d3d11va", "-hwaccel_device", "1"])
        for values in ((True, None), (17, None), (2, 32), (2, "-hwaccel")):
            with self.subTest(values=values), self.assertRaises(ValueError):
                DecodeOptions(*values)
