"""時序模型層與適應性個人化幅度測試（合成資料，非真人驗證）。"""

import random
import unittest

from rehab_records.temporal_model import (
    PHASES,
    WINDOW,
    TemporalGRU,
    adaptive_target,
    angle_to_progress,
    classify_angle_window,
    count_reps_from_phases,
    generate_dataset,
    progress_to_angle,
    rule_baseline_phase,
    synthetic_rep,
    windows_from_rep,
)


class SyntheticDataTest(unittest.TestCase):
    def test_dataset_is_labeled_synthetic(self):
        samples, meta = generate_dataset(reps_per_movement=5)
        self.assertTrue(samples)
        self.assertEqual(meta["kind"], "synthetic_theoretical_simulation")
        self.assertFalse(meta["is_real_human_data"])

    def test_rep_phases_cover_full_cycle(self):
        angles, phases = synthetic_rep(random.Random(1), "knee_extension", amplitude=0.9)
        self.assertEqual(len(angles), len(phases))
        for phase in PHASES:
            self.assertIn(phase, phases)

    def test_partial_amplitude_peak_below_full(self):
        angles, phases = synthetic_rep(random.Random(2), "knee_extension", amplitude=0.6)
        peak = max(a for a, p in zip(angles, phases) if p == "peak")
        self.assertLess(angle_to_progress(peak, "knee_extension"), 0.75)

    def test_windows_label_is_last_phase(self):
        angles, phases = synthetic_rep(random.Random(3), "trunk_lateral", amplitude=1.0)
        samples = windows_from_rep(angles, phases, "trunk_lateral")
        self.assertEqual(len(samples[0][0]), WINDOW)
        self.assertIn(samples[0][1], range(len(PHASES)))


class RuleBaselineTest(unittest.TestCase):
    def test_rule_baseline_phases(self):
        self.assertEqual(rule_baseline_phase([[0.0, 0.0, 1.0]]), "rest")
        self.assertEqual(rule_baseline_phase([[0.4, 0.3, 1.0]]), "rising")
        self.assertEqual(rule_baseline_phase([[0.9, 0.0, 1.0]]), "peak")
        self.assertEqual(rule_baseline_phase([[0.5, -0.3, 1.0]]), "returning")

    def test_classify_fallback_without_model(self):
        phase, conf = classify_angle_window(None, [95.0] * WINDOW, "knee_extension")
        self.assertEqual(phase, "rest")
        self.assertIsNone(conf)


class AdaptiveTargetTest(unittest.TestCase):
    def test_no_history_uses_starting_factor(self):
        result = adaptive_target([], "knee_extension")
        self.assertEqual(result["target_factor"], 0.8)
        self.assertIn("非診斷", result["suggestion"])

    def test_target_follows_personal_history(self):
        low = adaptive_target([0.55] * 10, "knee_extension")
        high = adaptive_target([0.95] * 10, "knee_extension")
        self.assertLess(low["target_angle"], high["target_angle"])

    def test_target_clamped(self):
        result = adaptive_target([0.2] * 5, "elbow_flexion")
        self.assertGreaterEqual(result["target_factor"], 0.5)
        result = adaptive_target([1.3] * 5, "elbow_flexion")
        self.assertLessEqual(result["target_factor"], 1.0)

    def test_target_angle_matches_progress(self):
        result = adaptive_target([0.7] * 8, "trunk_lateral")
        self.assertAlmostEqual(
            result["target_angle"],
            progress_to_angle(result["target_factor"], "trunk_lateral"),
            places=2,
        )


class RepCountingTest(unittest.TestCase):
    def test_count_complete_cycles(self):
        phases = ["rest", "rising", "peak", "returning", "rest"] * 3
        self.assertEqual(count_reps_from_phases(phases), 3)

    def test_partial_without_peak_not_counted(self):
        self.assertEqual(count_reps_from_phases(["rest", "rising", "returning", "rest"]), 0)


class TrainingSmokeTest(unittest.TestCase):
    def test_short_training_learns_and_inference_runs(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("訓練需要 NumPy（knee-video 環境）")
        from rehab_records.temporal_train import train

        weights, metrics = train(epochs=3, reps_per_movement=40, log=lambda *_: None)
        self.assertGreater(metrics["final"]["val_accuracy"], 0.25)
        model = TemporalGRU(weights)
        angles, _ = synthetic_rep(random.Random(5), "knee_extension", amplitude=0.9)
        phase, conf = classify_angle_window(model, angles[:WINDOW], "knee_extension")
        self.assertIn(phase, PHASES)
        self.assertGreater(conf, 0.0)
        self.assertLessEqual(conf, 1.0)


if __name__ == "__main__":
    unittest.main()
