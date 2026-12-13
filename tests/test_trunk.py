"""Exercise frontal-view geometry and count completed cycles on each side."""

import math
from types import SimpleNamespace
import unittest

from rehab_records import validate_record
from rehab_records.contract import SCHEMA_VERSION
from rehab_records.trunk import TRUNK_POINTS, TrunkCounter, TrunkSettings, trunk_angle, trunk_measurement


def frontal_pose(angle=0, *, shift=0, shoulder_width=150, hip_width=100):
    pose = [None] * 25
    hip_x = 360 + shift
    shoulder_x = hip_x + 220 * math.tan(math.radians(angle))
    points = ((shoulder_x + shoulder_width / 2, 220),
              (shoulder_x - shoulder_width / 2, 220),
              (hip_x + hip_width / 2, 440),
              (hip_x - hip_width / 2, 440))
    for index, (x, y) in zip(TRUNK_POINTS, points):
        pose[index] = SimpleNamespace(x=x / 800, y=y / 600, visibility=0.9, presence=0.9)
    return pose


class TrunkMeasurementTests(unittest.TestCase):
    def test_signed_front_view_angles_use_pixel_coordinates(self):
        settings = TrunkSettings()
        for angle in (-23, 0, 23):
            with self.subTest(angle=angle):
                measured = trunk_angle(frontal_pose(angle), 800, 600, settings)
                self.assertAlmostEqual(measured, angle)

    def test_mirror_and_translation_preserve_anatomical_direction(self):
        pose = frontal_pose(25, shift=115)
        self.assertAlmostEqual(trunk_angle(pose, 800, 600, TrunkSettings()), 25)
        for index in TRUNK_POINTS:
            pose[index].x = 1 - pose[index].x
        self.assertAlmostEqual(trunk_angle(pose, 800, 600, TrunkSettings(mirrored=True)), 25)
        self.assertAlmostEqual(trunk_angle(frontal_pose(shift=115), 800, 600, TrunkSettings()), 0)

    def test_narrow_crossed_and_inverted_poses_are_unreadable(self):
        profile = frontal_pose(shoulder_width=14, hip_width=20)
        crossed = frontal_pose(hip_width=-100)
        inverted = frontal_pose()
        for index in TRUNK_POINTS:
            inverted[index].y = 1 - inverted[index].y
        for pose in (profile, crossed, inverted):
            self.assertEqual(trunk_measurement(pose, 800, 600, TrunkSettings()),
                             (None, "unreadable_view"))

    def test_missing_shoulder_or_hip_preserves_the_reason(self):
        for index in TRUNK_POINTS:
            with self.subTest(index=index):
                pose = frontal_pose()
                pose[index].presence = 0.1
                self.assertEqual(trunk_measurement(pose, 800, 600, TrunkSettings()),
                                 (None, "keypoints_missing"))

    def test_depth_separates_a_turned_shoulder_from_a_frontal_bend(self):
        pose = frontal_pose(-20)
        left_shoulder, right_shoulder = (pose[index] for index in TRUNK_POINTS[:2])
        left_shoulder.z, right_shoulder.z = -0.14, 0.14
        self.assertEqual(trunk_measurement(pose, 800, 600, TrunkSettings()),
                         (None, "unreadable_view"))

        # Mild monocular depth jitter (~1.2x shoulder x-span) on slight off-axis seating stays readable.
        left_shoulder.z, right_shoulder.z = -0.11, 0.11
        self.assertAlmostEqual(trunk_angle(pose, 800, 600, TrunkSettings()), -20)

        left_shoulder.z, right_shoulder.z = -0.04, 0.04
        self.assertAlmostEqual(trunk_angle(pose, 800, 600, TrunkSettings()), -20)
        left_shoulder.z = math.nan
        self.assertAlmostEqual(trunk_angle(pose, 800, 600, TrunkSettings()), -20)


class TrunkCounterTests(unittest.TestCase):
    def run_angles(self, angles, **kwargs):
        counter = TrunkCounter(TrunkSettings(settle_ms=100, **kwargs))
        for index, angle in enumerate(angles):
            counter.step(index * 100, angle)
        duration = len(angles) * 100
        summaries = counter.finish(duration)
        has_gap = any(event["kind"] == "gap" for event in counter.events)
        validate_record(dict(schema_version=SCHEMA_VERSION, record_id="trunk-test", session_id="trunk-test",
                             subject_id="test", source=dict(kind="synthetic", reference="counter test"),
                             started_at="2026-12-12T00:00:00+08:00", exercise="trunk_side_bend",
                             sides=["left", "right"], status="limited" if has_gap else "ok",
                             duration_ms=duration, events=counter.events, summaries=summaries, error=None))
        return counter.events, {summary["side"]: summary for summary in summaries}

    def test_one_complete_cycle_per_side_after_stable_center(self):
        events, summary = self.run_angles([0, 0, 12, 20, 20, 20, 0, 0, -12, -24, -24, -24, 0, 0])
        self.assertEqual([(event["kind"], event["side"], event["start_ms"], event["end_ms"])
                          for event in events], [("complete", "left", 200, 700),
                                                ("complete", "right", 800, 1300)])
        self.assertEqual([summary[side]["actual_complete_total"] for side in ("left", "right")], [1, 1])

    def test_crossing_to_other_side_without_stable_center_remains_unknown(self):
        angles = [0, 0, 18, 18, 18, 0, -20, -20, -20, 0, 0, -20, -20, -20, 0, 0]
        events, summary = self.run_angles(angles)
        self.assertEqual([(event["kind"], event["side"], event["reason"]) for event in events],
                         [("gap", "unknown", "incomplete_cycle"), ("complete", "right", None)])
        for side in ("left", "right"):
            self.assertIsNone(summary[side]["actual_complete_total"])
            self.assertEqual(summary[side]["gap_segments"], 1)

    def test_target_holds_need_continuity_and_each_side_uses_its_target(self):
        # Two short left holds and one long right bend below the right target are partial.
        angles = [0, 0, 18, 18, 12, 18, 18, 0, 0, -19, -19, -19, -19, 0, 0]
        events, summary = self.run_angles(angles, right_target_angle=22)
        self.assertEqual([(event["kind"], event["side"]) for event in events],
                         [("partial", "left"), ("partial", "right")])
        self.assertEqual([summary[side]["actual_complete_total"] for side in ("left", "right")], [0, 0])

    def test_missing_landmarks_during_a_hold_invalidate_that_cycle(self):
        events, summary = self.run_angles([0, 0, -22, -22, None, None, -22, -22, -22, 0, 0])
        self.assertEqual(events, [dict(kind="gap", side="unknown", start_ms=200, end_ms=1000,
                                       reason="keypoints_missing")])
        self.assertEqual([summary[side]["confirmed_complete"] for side in ("left", "right")], [0, 0])

    def test_ending_before_return_remains_unknown(self):
        events, summary = self.run_angles([0, 0, 20, 20, 20, 0])
        self.assertEqual([(event["kind"], event["end_ms"], event["reason"]) for event in events],
                         [("gap", 600, "incomplete_cycle")])
        self.assertEqual(summary["left"]["confirmed_complete"], 0)

    def test_invalid_settings_are_rejected(self):
        for settings in (TrunkSettings(left_target_angle=10), TrunkSettings(right_target_angle=90),
                         TrunkSettings(excursion=0), TrunkSettings(visibility=math.nan),
                         TrunkSettings(hold_ms=0), TrunkSettings(mirrored=1)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                TrunkCounter(settings)
