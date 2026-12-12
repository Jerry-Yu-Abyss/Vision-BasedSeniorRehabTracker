"""Preparation stability cannot span different inference coordinate systems."""

import unittest

from rehab_records.preparation import PreparationTracker


FULL = (640, 480, None)
CROP = (640, 480, (100, 40, 600, 460))


class PreparationContinuityTests(unittest.TestCase):
    def test_legacy_calls_keep_the_existing_stability_requirement(self):
        tracker = PreparationTracker()
        self.assertFalse(tracker.update({'eligible': True}, 0)['stable'])
        self.assertFalse(tracker.update({'eligible': True}, 800)['stable'])
        result = tracker.update({'eligible': True}, 1600)
        self.assertTrue(result['stable'])
        self.assertIsNone(result['coordinate_context'])

    def test_switch_from_full_frame_to_crop_restarts_observation_window(self):
        tracker = PreparationTracker()
        for timestamp in (0, 800, 1600):
            result = tracker.update({'eligible': True}, timestamp, FULL)
        self.assertTrue(result['stable'])
        self.assertFalse(tracker.update({'eligible': True}, 2000, CROP)['stable'])
        self.assertFalse(tracker.update({'eligible': True}, 2800, CROP)['stable'])
        self.assertTrue(tracker.update({'eligible': True}, 3600, CROP)['stable'])

    def test_alternating_sources_cannot_accumulate_a_stable_result(self):
        tracker = PreparationTracker()
        for index in range(8):
            context = FULL if index % 2 == 0 else CROP
            result = tracker.update({'eligible': True}, index * 800, context)
            self.assertFalse(result['stable'])
            self.assertEqual(result['coordinate_context'], context)

    def test_frame_size_change_resets_even_when_pixel_crop_is_unchanged(self):
        tracker = PreparationTracker()
        for timestamp in (0, 800, 1600):
            result = tracker.update({'eligible': True}, timestamp, CROP)
        self.assertTrue(result['stable'])
        resized_context = (1280, 960, CROP[2])
        result = tracker.update({'eligible': True}, 1800, resized_context)
        self.assertFalse(result['stable'])
        self.assertEqual(result['coordinate_context'], resized_context)

    def test_loss_and_long_gap_still_reset_with_the_same_context(self):
        tracker = PreparationTracker()
        for timestamp in (0, 800, 1600):
            tracker.update({'eligible': True}, timestamp, CROP)
        self.assertFalse(tracker.update({'eligible': False}, 1800, CROP)['stable'])
        self.assertFalse(tracker.update({'eligible': True}, 2000, CROP)['stable'])
        self.assertFalse(tracker.update({'eligible': True}, 4000, CROP)['stable'])

    def test_current_source_overrides_a_stale_report_field(self):
        tracker = PreparationTracker()
        report = {'eligible': True, 'coordinate_context': CROP}
        result = tracker.update(report, 0, FULL)
        self.assertEqual(result['coordinate_context'], FULL)
        self.assertEqual(report['coordinate_context'], CROP)
        with self.assertRaises(ValueError):
            tracker.update(report, 0, CROP)
        self.assertEqual(tracker.coordinate_context, FULL)


if __name__ == '__main__':
    unittest.main()
