"""Full pose identity, confidence filtering and saved overlay compatibility."""

from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest import mock

from rehab_records import load_records
from rehab_records.gui import EXAMPLES
from rehab_records.live import draw_pose
from rehab_records.pose_overlay import KEY_POINT_COLOR, draw_pose_points, extract_pose_points
from rehab_records.review import load_evidence, validate_analysis
from rehab_records.video import VideoAnalysis, _preview_image, analyse_video, draw_trace_overlay, save_evidence


def landmarks():
    return [SimpleNamespace(x=(i + 1) / 40, y=.3 if i < 20 else .7,
                            visibility=1., presence=1.) for i in range(33)]


def analysis_with(points):
    record = load_records(EXAMPLES / 't2.json')[0]
    return VideoAnalysis(record, dict(video_sha256='a' * 64, decoded_frames=1),
                         [dict(time_ms=0, angle_deg=90., phase='合成測試', pose_points=points)])


class FullPoseTests(unittest.TestCase):
    def setUp(self):
        self.frame = SimpleNamespace(shape=(240, 320, 3))

    def test_extract_keeps_all_indices_both_sides_face_hands_and_feet(self):
        points = landmarks()
        result = extract_pose_points([points], .65)
        self.assertEqual(len(result), 33)
        self.assertEqual(result, [[p.x, p.y] for p in points])
        self.assertEqual(points[0].x, result[0][0])  # No rounding drift on review.

    def test_uncertain_outside_or_missing_points_stay_null_without_index_shift(self):
        points = landmarks()
        points[0].visibility = .64
        points[3].presence = .64
        points[6].x = float('nan')
        points[9].y = 1.01
        points[11] = None
        points[15].presence = None
        points[20].x = 0.
        points[21].x = 1.
        result = extract_pose_points([points], .65)
        self.assertEqual([i for i, p in enumerate(result) if p is None], [0, 3, 6, 9, 11, 15])
        self.assertEqual(result[32], [points[32].x, points[32].y])
        self.assertEqual((result[20][0], result[21][0]), (0., 1.))
        for poses in ([], None, [points, points], [[]], [points[:32]]):
            self.assertIsNone(extract_pose_points(poses, .65))

    def test_all_invisible_keeps_33_null_slots_and_draws_no_bones(self):
        points = landmarks()
        for p in points:
            p.visibility = .1
        saved = extract_pose_points([points], .65)
        self.assertEqual(saved, [None] * 33)
        cv = mock.Mock()
        draw_pose_points(cv, self.frame, saved, 'knee_extension')
        cv.circle.assert_not_called()
        cv.line.assert_not_called()

    def test_region_connections_never_bridge_a_missing_joint(self):
        saved = extract_pose_points([landmarks()], .65)
        cv = mock.Mock()
        draw_pose_points(cv, self.frame, saved, 'elbow_flexion_extension', side='left')
        self.assertEqual(cv.circle.call_count, 3)
        self.assertEqual(cv.line.call_count, 2)
        saved[13] = None
        cv.reset_mock()
        draw_pose_points(cv, self.frame, saved, 'elbow_flexion_extension', side='left')
        self.assertEqual(cv.circle.call_count, 2)
        cv.line.assert_not_called()

    def test_live_and_review_draw_the_same_rehab_region_for_each_exercise_and_validity(self):
        points = landmarks()
        points[13].visibility = .1
        for exercise, side, count in (('knee_extension', 'left', 3), ('knee_extension', 'right', 3),
                                      ('elbow_flexion_extension', 'left', 2), ('trunk_side_bend', 'both', 4)):
            for angle in (40., None):
                with self.subTest(exercise=exercise, side=side, angle=angle):
                    live, review = mock.Mock(), mock.Mock()
                    draw_pose(live, self.frame, [points], .65, side, exercise=exercise,
                              valid=angle is not None, full_body=True)
                    draw_trace_overlay(review, self.frame,
                                       dict(pose_points=extract_pose_points([points], .65),
                                            time_ms=1000, angle_deg=angle), exercise, side=side)
                    self.assertEqual(live.circle.call_args_list, review.circle.call_args_list)
                    self.assertEqual(live.line.call_args_list, review.line.call_args_list)
                    self.assertEqual(live.circle.call_count, count)
                    if angle is None:
                        self.assertTrue(all(c.args[3] == (0, 130, 255) for c in live.line.call_args_list))

    def test_analysis_preview_uses_same_saved_full_pose(self):
        cv = mock.Mock()
        cv.resize.return_value = self.frame
        cv.imencode.return_value = (True, SimpleNamespace(tobytes=lambda: b'preview'))
        saved = extract_pose_points([landmarks()], .65)
        _preview_image(cv, self.frame, saved, 90., 1000, 'knee_extension', side='left')
        self.assertEqual(cv.circle.call_count, 3)
        self.assertEqual(cv.line.call_count, 2)
        self.assertEqual(sum(c.args[3] == KEY_POINT_COLOR for c in cv.circle.call_args_list), 3)

    def test_key_point_colors_match_exercise_and_active_side(self):
        saved = extract_pose_points([landmarks()], .65)
        cases = (
            ('knee_extension', 'left', {23, 25, 27}),
            ('knee_extension', 'right', {24, 26, 28}),
            ('elbow_flexion_extension', 'left', {11, 13, 15}),
            ('elbow_flexion_extension', 'right', {12, 14, 16}),
            ('trunk_side_bend', 'both', {11, 12, 23, 24}),
        )
        for exercise, side, expected in cases:
            with self.subTest(exercise=exercise, side=side):
                cv = mock.Mock()
                draw_pose_points(cv, self.frame, saved, exercise, side=side)
                self.assertEqual(len(cv.circle.call_args_list), len(expected))
                expected_pixels = {(round(saved[i][0]*320), round(saved[i][1]*240)) for i in expected}
                self.assertEqual({c.args[1] for c in cv.circle.call_args_list}, expected_pixels)
                for call in cv.circle.call_args_list:
                    self.assertEqual(call.args[2], 6)
                    self.assertEqual(call.args[3], KEY_POINT_COLOR)
                if exercise == 'trunk_side_bend':
                    self.assertEqual(cv.line.call_count, 5)  # Four torso edges and midpoint axis.
                else:
                    self.assertEqual(cv.line.call_count, 2)
                    self.assertTrue(all(c.args[1] in expected_pixels and c.args[2] in expected_pixels
                                        for c in cv.line.call_args_list))

    def test_missing_key_point_is_not_drawn_and_unknown_side_is_not_guessed(self):
        saved = extract_pose_points([landmarks()], .65)
        saved[13] = None
        cv = mock.Mock()
        draw_pose_points(cv, self.frame, saved, 'elbow_flexion_extension', side='left', valid=False)
        self.assertEqual(sum(c.args[3] == KEY_POINT_COLOR for c in cv.circle.call_args_list), 2)
        self.assertTrue(all(c.args[3] == (0, 130, 255) for c in cv.line.call_args_list))
        cv.reset_mock()
        draw_pose_points(cv, self.frame, saved, 'elbow_flexion_extension')
        cv.circle.assert_not_called()
        cv.line.assert_not_called()

    def test_region_display_does_not_discard_saved_full_pose(self):
        saved = extract_pose_points([landmarks()], .65)
        original = deepcopy(saved)
        cv = mock.Mock()
        draw_pose_points(cv, self.frame, saved, 'knee_extension', side='left')
        self.assertEqual(saved, original)
        self.assertEqual(len(saved), 33)
        self.assertEqual(cv.circle.call_count, 3)

    def test_compact_legacy_evidence_key_points_also_use_highlight_color(self):
        for exercise, points in (('knee_extension', [[.1,.2],[.2,.3],[.3,.4]]),
                                  ('elbow_flexion_extension', [[.1,.2],None,[.3,.4]]),
                                  ('trunk_side_bend', [[.1,.2],[.2,.3],[.3,.4],[.4,.5]])):
            with self.subTest(exercise=exercise):
                cv = mock.Mock()
                draw_trace_overlay(cv, self.frame, dict(points=points, time_ms=0, angle_deg=20), exercise)
                self.assertTrue(all(c.args[3] == KEY_POINT_COLOR for c in cv.circle.call_args_list))

    def test_new_missing_pose_never_falls_back_to_unfiltered_legacy_points(self):
        cv = mock.Mock()
        draw_trace_overlay(cv, self.frame,
                           dict(pose_points=None, points=[[.1, .2], [.2, .3]], time_ms=0, angle_deg=None),
                           'knee_extension')
        cv.circle.assert_not_called()
        cv.line.assert_not_called()

    def test_old_compact_evidence_still_draws_its_original_points(self):
        cv = mock.Mock()
        draw_trace_overlay(cv, self.frame,
                           dict(points=[[.1, .2], [.2, .3], [.3, .4]], time_ms=0, angle_deg=90),
                           'knee_extension')
        self.assertEqual(cv.circle.call_count, 3)
        self.assertEqual(cv.line.call_count, 2)

    def test_full_pose_evidence_roundtrip_and_strict_coordinate_validation(self):
        saved = extract_pose_points([landmarks()], .65)
        saved[5] = None
        analysis = analysis_with(saved)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'full.json'
            save_evidence(analysis, path)
            self.assertEqual(load_evidence(path).trace, analysis.trace)
        for points in ([None] * 32, [None] * 34, {}, [[True, .5]] * 33,
                       [[float('nan'), .5]] * 33, [[1.01, .5]] * 33, [[.5]] * 33):
            with self.subTest(points=repr(points)[:40]):
                invalid = deepcopy(analysis)
                invalid.trace[0]['pose_points'] = points
                with self.assertRaisesRegex(ValueError, 'pose_points'):
                    validate_analysis(invalid)
        validate_analysis(analysis_with(None))
        validate_analysis(analysis_with([None] * 33))

    def test_video_pipeline_persists_full_pose_and_no_detection_without_changing_angle(self):
        cv = mock.Mock()
        capture = cv.VideoCapture.return_value
        capture.read.side_effect = [(True, self.frame), (True, self.frame), (False, None)]
        capture.get.side_effect = [10., 2., 0., 100.]
        pose = landmarks()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'synthetic.mp4'
            path.touch()
            with (mock.patch('rehab_records.video.load_pose_runtime', return_value=(cv, None, b'm', 'hash')),
                  mock.patch('rehab_records.video.create_pose_detector', return_value=nullcontext(None)),
                  mock.patch('rehab_records.video.measure_pose', side_effect=[([pose], 90., None), ([], None, 'no_detection')]),
                  mock.patch('rehab_records.video.importlib.metadata.version', return_value='test')):
                result = analyse_video(path, side='left', subject_id='synthetic')
        self.assertEqual(result.trace[0]['pose_points'], [[p.x, p.y] for p in pose])
        self.assertEqual(result.trace[0]['angle_deg'], 90.)
        self.assertIsNone(result.trace[1]['pose_points'])
        self.assertIsNone(result.trace[1]['angle_deg'])
        validate_analysis(result)


if __name__ == '__main__':
    unittest.main()
