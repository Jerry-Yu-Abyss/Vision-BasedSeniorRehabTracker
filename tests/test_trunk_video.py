"""Check that the video pipeline records both sides and retains unknown gaps."""

from contextlib import nullcontext
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

from rehab_records.video import analyse_video


def landmarks_for_angle(angle):
    angle = math.radians(angle)
    center_x = .5 + math.sin(angle) * 200 / 1280
    center_y = .65 - math.cos(angle) * 200 / 720
    points = [None] * 33
    for index, x, y in ((11, center_x + .08, center_y), (12, center_x - .08, center_y),
                        (23, .56, .65), (24, .44, .65)):
        points[index] = SimpleNamespace(x=x, y=y, z=0, visibility=1, presence=1)
    return points


class TrunkVideoTests(unittest.TestCase):
    def test_video_dispatch_keeps_signed_angles_and_an_unknown_gap_for_both_sides(self):
        angles = [0] * 5 + [25] * 6 + [0] * 5 + [-24] * 6 + [0] * 5 + [None] * 4
        frame = SimpleNamespace(shape=(720, 1280, 3))
        capture = mock.Mock()
        capture.read.side_effect = [(True, frame) for _ in angles] + [(False, None)]
        capture.get.side_effect = [10, len(angles)] + [100 * index for index in range(len(angles))]
        cv2 = mock.Mock()
        cv2.VideoCapture.return_value = capture
        detector = mock.Mock()
        detector.detect_for_video.side_effect = [
            SimpleNamespace(pose_landmarks=[landmarks_for_angle(angle)] if angle is not None else [])
            for angle in angles
        ]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.mp4"
            path.touch()
            with (mock.patch("rehab_records.video.load_pose_runtime", return_value=(cv2, mock.Mock(), b"", "model")),
                  mock.patch("rehab_records.video.create_pose_detector", return_value=nullcontext(detector)),
                  mock.patch("rehab_records.video.importlib.metadata.version", return_value="test")):
                result = analyse_video(path, exercise="trunk_side_bend", side="both", subject_id="test")

        capture.release.assert_called_once()
        self.assertEqual(result.record["sides"], ["left", "right"])
        self.assertEqual(result.record["status"], "limited")
        self.assertEqual([(event["kind"], event["side"]) for event in result.record["events"]],
                         [("complete", "left"), ("complete", "right"), ("gap", "unknown")])
        self.assertEqual([(item["confirmed_complete"], item["actual_complete_total"])
                          for item in result.record["summaries"]], [(1, None), (1, None)])
        self.assertAlmostEqual(result.trace[8]["angle_deg"], 25)
        self.assertAlmostEqual(result.trace[19]["angle_deg"], -24)
        self.assertEqual(result.trace[-1]["reason"], "no_detection")
