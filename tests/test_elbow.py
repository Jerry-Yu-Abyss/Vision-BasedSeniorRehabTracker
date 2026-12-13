"""Exercise elbow geometry, video analysis dispatch, and verification CLI."""

import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from rehab_records import SCHEMA_VERSION, validate_record
from rehab_records.elbow import (
    ELBOW_COUNTER_VERSION, ELBOW_POINTS, ElbowCounter, ElbowSettings, elbow_angle,
)
from rehab_records.knee import KneeSettings
from rehab_records.video import VideoAnalysis, analyse_video, measure_pose, save_evidence
from tools import verify_elbow_video


FRAME_WIDTH, FRAME_HEIGHT = 800, 600


def arm_landmarks(side, angle, rotation=0):
    def point(distance, heading):
        heading = math.radians(heading)
        return SimpleNamespace(
            x=.5 + distance * math.cos(heading) / FRAME_WIDTH,
            y=.5 + distance * math.sin(heading) / FRAME_HEIGHT,
            visibility=.95, presence=.95,
        )

    landmarks = [None] * 33
    shoulder, elbow, wrist = ELBOW_POINTS[side]
    landmarks[shoulder] = point(120, rotation)
    landmarks[elbow] = point(0, rotation)
    landmarks[wrist] = point(130, rotation + angle)
    return landmarks


class ElbowAngleTests(unittest.TestCase):
    def test_selected_arm_uses_pixels_and_does_not_substitute_other_side(self):
        for side, other in (("right", "left"), ("left", "right")):
            pose = arm_landmarks(side, 63, rotation=22)
            self.assertAlmostEqual(elbow_angle(pose, FRAME_WIDTH, FRAME_HEIGHT, side, .65), 63)
            self.assertIsNone(elbow_angle(pose, FRAME_WIDTH, FRAME_HEIGHT, other, .65))

    def test_short_pose_and_low_confidence_wrist_return_missing(self):
        pose = arm_landmarks("left", 63)
        wrist = pose[ELBOW_POINTS["left"][2]]
        self.assertIsNone(elbow_angle(pose[:15], FRAME_WIDTH, FRAME_HEIGHT, "left", .65))
        wrist.visibility = .1
        self.assertIsNone(elbow_angle(pose, FRAME_WIDTH, FRAME_HEIGHT, "left", .65))
        wrist.visibility, wrist.presence = .95, .1
        self.assertIsNone(elbow_angle(pose, FRAME_WIDTH, FRAME_HEIGHT, "left", .65))


class ElbowCounterTests(unittest.TestCase):
    def run_angles(self, angles):
        counter = ElbowCounter("left")
        phases = [counter.step(i * 100, angle) for i, angle in enumerate(angles)]
        return counter, phases, counter.finish(len(angles) * 100)

    def test_stays_complete_once_through_hold_and_waits_for_stable_return(self):
        cycle = [160, 160, 160, 120, 120, 120, 70, 70, 70, 65, 65, 65, 160, 160, 160]
        counter, phases, summary = self.run_angles(cycle)
        self.assertEqual(phases[7], "彎肘中")
        self.assertEqual(phases[8], "已達目標，等待返回")
        self.assertEqual(summary["confirmed_complete"], 1)
        self.assertEqual(counter.events, [
            dict(kind="complete", side="left", start_ms=300, end_ms=1400, reason=None),
        ])
        _, _, repeats = self.run_angles(cycle + cycle)
        self.assertEqual(repeats["confirmed_complete"], 2)

    def test_separated_target_periods_do_not_combine_to_satisfy_hold(self):
        counter, _, summary = self.run_angles([160] * 3 + [120] * 3 + [70, 70, 80, 70, 70] + [160] * 3)
        self.assertEqual((summary["confirmed_complete"], summary["partial"]), (0, 1))
        self.assertEqual(counter.events[0]["reason"], "target_not_reached")

    def test_missing_wrist_breaks_attempt_and_records_gap(self):
        angles = [160] * 3 + [118] * 3 + [70, 70, 70, 70, 70] + [160] * 3
        counter = ElbowCounter("left")
        for i, angle in enumerate(angles):
            pose = arm_landmarks("left", angle)
            if i == 8:
                pose[ELBOW_POINTS["left"][2]].presence = .25
            measured = elbow_angle(pose, FRAME_WIDTH, FRAME_HEIGHT, "left", counter.settings.visibility)
            counter.step(i * 100, measured)
        summary = counter.finish(len(angles) * 100)
        self.assertEqual((summary["confirmed_complete"], summary["partial"], summary["gap_segments"]), (0, 0, 1))
        self.assertIsNone(summary["actual_complete_total"])
        self.assertEqual(counter.events, [
            dict(kind="gap", side="left", start_ms=300, end_ms=1300, reason="keypoints_missing"),
        ])

    def test_reaching_target_without_return_is_an_incomplete_cycle(self):
        counter, _, summary = self.run_angles([160] * 3 + [120] * 3 + [65] * 5)
        self.assertEqual(summary["confirmed_complete"], 0)
        self.assertEqual(counter.events[0]["reason"], "incomplete_cycle")

    def test_rotating_a_straight_arm_does_not_count_as_elbow_flexion(self):
        angles = [elbow_angle(arm_landmarks("left", 168, rotation), FRAME_WIDTH, FRAME_HEIGHT, "left", .65)
                  for rotation in (270, 270, 270, 230, 180, 110, 100, 100, 180, 230, 270, 270, 270)]
        counter, _, summary = self.run_angles(angles)
        self.assertEqual(summary["actual_complete_total"], 0)
        self.assertEqual(counter.events, [])

    def test_hold_and_direction_settings_are_validated(self):
        for settings in (ElbowSettings(start_angle=75), ElbowSettings(target_angle=175),
                         ElbowSettings(excursion=0), ElbowSettings(visibility=math.nan),
                         ElbowSettings(hold_ms=0), ElbowSettings(hold_ms=True)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                ElbowCounter("left", settings)


class ElbowVideoDispatchTests(unittest.TestCase):
    def test_video_rejects_unsupported_exercise_and_mismatched_settings(self):
        with self.assertRaisesRegex(ValueError, "本機影片分析目前支援"):
            analyse_video("unused.mp4", side="left", subject_id="test", exercise="walking")
        with self.assertRaisesRegex(ValueError, "肘角設定"):
            analyse_video("unused.mp4", side="left", subject_id="test",
                          exercise="elbow_flexion_extension", settings=KneeSettings())
        with self.assertRaisesRegex(ValueError, "膝角設定"):
            analyse_video("unused.mp4", side="left", subject_id="test",
                          exercise="knee_extension", settings=ElbowSettings())

    def test_measure_pose_elbow_reports_single_multi_and_missing_states(self):
        frame = SimpleNamespace(shape=(FRAME_HEIGHT, FRAME_WIDTH, 3))
        cv2, mp, detector = mock.Mock(COLOR_BGR2RGB=1), mock.Mock(), mock.Mock()
        settings = ElbowSettings()

        detector.detect_for_video.return_value.pose_landmarks = [arm_landmarks("left", 68)]
        _, angle, _ = measure_pose(cv2, mp, detector, frame, 100, "left", settings,
                                   exercise="elbow_flexion_extension")
        self.assertAlmostEqual(angle, 68)

        detector.detect_for_video.return_value.pose_landmarks = []
        _, angle, reason = measure_pose(cv2, mp, detector, frame, 200, "left", settings,
                                        exercise="elbow_flexion_extension")
        self.assertIsNone(angle)
        self.assertEqual(reason, "no_detection")

        detector.detect_for_video.return_value.pose_landmarks = [arm_landmarks("left", 68)] * 2
        _, angle, reason = measure_pose(cv2, mp, detector, frame, 300, "left", settings,
                                        exercise="elbow_flexion_extension")
        self.assertIsNone(angle)
        self.assertEqual(reason, "unreadable_view")

    def test_analyse_video_elbow_outputs_valid_record_and_metadata(self):
        angles = [160, 160, 160, 120, 120, 120, 68, 68, 68, 68, 160, 160, 160, 160]
        frames = [SimpleNamespace(shape=(FRAME_HEIGHT, FRAME_WIDTH, 3)) for _ in angles]

        class FakeCapture:
            def __init__(self):
                self.index = 0

            def isOpened(self):
                return True

            def get(self, prop):
                if prop == 1:
                    return 10.0
                if prop == 2:
                    return len(frames)
                return (self.index - 1) * 100.0

            def read(self):
                if self.index >= len(frames):
                    return False, None
                frame = frames[self.index]
                self.index += 1
                return True, frame

            def release(self):
                pass

        cv2 = SimpleNamespace(CAP_PROP_FPS=1, CAP_PROP_FRAME_COUNT=2, CAP_PROP_POS_MSEC=3,
                              VideoCapture=lambda _: FakeCapture())
        detector = mock.MagicMock()
        detector.__enter__.return_value = detector
        measured = [([arm_landmarks("left", angle)], float(angle), "keypoints_missing") for angle in angles]
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "elbow.mp4"
            video.write_bytes(b"synthetic-video")
            with mock.patch("rehab_records.video.load_pose_runtime", return_value=(cv2, mock.Mock(), b"model", "a" * 64)), \
                 mock.patch("rehab_records.video.create_pose_detector", return_value=detector), \
                 mock.patch("rehab_records.video.measure_pose", side_effect=measured), \
                 mock.patch("rehab_records.video.importlib.metadata.version", return_value="1.0.0"):
                analysis = analyse_video(video, side="left", subject_id="synthetic-elbow",
                                         exercise="elbow_flexion_extension")
        validate_record(analysis.record)
        self.assertEqual(analysis.record["exercise"], "elbow_flexion_extension")
        self.assertEqual(analysis.record["status"], "ok")
        self.assertEqual(analysis.record["summaries"][0]["confirmed_complete"], 1)
        self.assertEqual(analysis.metadata["counter_version"], ELBOW_COUNTER_VERSION)
        self.assertEqual(analysis.metadata["settings"]["hold_ms"], 200)
        self.assertEqual(analysis.metadata["angle_definition"],
                         "2D pixel shoulder-elbow-wrist inner angle; degrees")


class VerifyElbowVideoTests(unittest.TestCase):
    def make_evidence_and_annotation(self):
        sha = "b" * 64
        trace = [
            dict(time_ms=0, angle_deg=160.0, reason=None, phase="起始位"),
            dict(time_ms=1000, angle_deg=120.0, reason=None, phase="彎肘中"),
            dict(time_ms=1300, angle_deg=70.0, reason=None, phase="彎肘中"),
            dict(time_ms=1550, angle_deg=68.0, reason=None, phase="已達目標，等待返回"),
            dict(time_ms=2000, angle_deg=155.0, reason=None, phase="起始位"),
        ]
        record = dict(
            schema_version=SCHEMA_VERSION,
            record_id="video-elbow-verify",
            session_id="session-elbow-verify",
            subject_id="synthetic-elbow",
            source=dict(kind="model", reference="prototype"),
            started_at="2026-12-12T18:00:00+08:00",
            exercise="elbow_flexion_extension",
            sides=["left"],
            status="ok",
            duration_ms=2100,
            events=[dict(kind="complete", side="left", start_ms=1000, end_ms=2000, reason=None)],
            summaries=[dict(side="left", confirmed_complete=1, partial=0, gap_segments=0, actual_complete_total=1,
                            min_angle_deg=65.0, max_angle_deg=160.0, rom_deg=95.0)],
            error=None,
        )
        metadata = dict(
            video_sha256=sha,
            decoded_frames=len(trace),
            settings=dict(target_angle=75.0, hold_ms=200),
        )
        annotation = dict(
            video_sha256=sha,
            side="left",
            tolerance_ms=400,
            repetitions=[dict(start_ms=900, hold_start_ms=1350, hold_end_ms=1600, end_ms=2050)],
        )
        return VideoAnalysis(record, metadata, trace), annotation

    def test_compare_passes_matching_cycle_and_detects_failures(self):
        analysis, annotation = self.make_evidence_and_annotation()
        passed = verify_elbow_video.compare(analysis, annotation)
        self.assertTrue(passed["passed"])
        self.assertEqual(passed["repetitions"][0]["model_target_span_ms"], [1300, 1550])

        shifted = dict(annotation, repetitions=[dict(start_ms=400, hold_start_ms=1350, hold_end_ms=1600, end_ms=2050)])
        failed_tol = verify_elbow_video.compare(analysis, shifted)
        self.assertFalse(failed_tol["passed"])
        self.assertTrue(any("時間容差" in item for item in failed_tol["problems"]))

        no_overlap = dict(annotation, repetitions=[dict(start_ms=900, hold_start_ms=1600, hold_end_ms=1800, end_ms=2050)])
        failed_hold = verify_elbow_video.compare(analysis, no_overlap)
        self.assertFalse(failed_hold["passed"])
        self.assertTrue(any("連續達標" in item for item in failed_hold["problems"]))

    def test_compare_rejects_mismatched_inputs(self):
        analysis, annotation = self.make_evidence_and_annotation()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify_elbow_video.compare(analysis, dict(annotation, video_sha256="c" * 64))
        with self.assertRaisesRegex(ValueError, "本人活動側"):
            verify_elbow_video.compare(analysis, dict(annotation, side="right"))
        with self.assertRaisesRegex(ValueError, "時間容差"):
            verify_elbow_video.compare(analysis, dict(annotation, tolerance_ms=-1))
        analysis.record["exercise"] = "knee_extension"
        with self.assertRaisesRegex(ValueError, "真人屈伸肘"):
            verify_elbow_video.compare(analysis, annotation)

    def test_cli_returns_zero_on_pass_one_on_fail_and_two_on_error(self):
        analysis, annotation = self.make_evidence_and_annotation()
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            evidence_path = folder / "evidence.json"
            annotation_path = folder / "annotation.json"
            output_path = folder / "result.json"
            save_evidence(analysis, evidence_path)
            annotation_path.write_text(json.dumps(annotation), encoding="utf-8")

            with mock.patch("sys.stdout", new_callable=io.StringIO):
                code = verify_elbow_video.main([str(annotation_path), str(evidence_path), "--output", str(output_path)])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(output_path.read_text(encoding="utf-8"))["passed"])

            annotation_path.write_text(json.dumps(dict(annotation, repetitions=[])), encoding="utf-8")
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                code = verify_elbow_video.main([str(annotation_path), str(evidence_path)])
            self.assertEqual(code, 1)

            annotation_path.write_text(json.dumps(dict(annotation, side="right")), encoding="utf-8")
            with mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as exited:
                verify_elbow_video.main([str(annotation_path), str(evidence_path)])
            self.assertEqual(exited.exception.code, 2)

            annotation_path.write_text(json.dumps(annotation), encoding="utf-8")
            script = Path(__file__).resolve().parents[1] / "tools" / "verify_elbow_video.py"
            completed = subprocess.run(
                [sys.executable, str(script), str(annotation_path), str(evidence_path)],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(json.loads(completed.stdout)["passed"])


if __name__ == "__main__":
    unittest.main()
