"""Step 3 tests: live video+trace recording, cleanup on error/cancel, and one-click review."""

from contextlib import nullcontext
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records import RecordStore, SCHEMA_VERSION, validate_record
from rehab_records.knee import KneeSettings
from rehab_records.live import BACKENDS, CameraSession, analyse_camera, draw_pose
from rehab_records.mvp import RehabMVP
from rehab_records.review import ReviewDecoder, validate_analysis
from rehab_records.video import VideoAnalysis, file_sha256


class LiveVideoRecordingTests(unittest.TestCase):
    def setUp(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Optional OpenCV packages unavailable")
        self.cv2, self.np = cv2, np

    def _fake_capture(self, frame_count=8):
        capture = mock.Mock()
        capture.isOpened.return_value = True
        serial = {"n": 0}

        def read():
            time.sleep(0.01)
            serial["n"] += 1
            return True, self.np.full((120, 160, 3), 20 + (serial["n"] * 20) % 200, dtype=self.np.uint8)

        capture.read.side_effect = read
        return capture

    def test_full_live_pose_survives_recording_store_reload_and_uses_full_preview(self):
        from types import SimpleNamespace
        pose = [SimpleNamespace(x=(i+1)/40, y=.5, visibility=1., presence=1.) for i in range(33)]
        pose[13].visibility = .1
        updates = []
        capture = self._fake_capture()
        with tempfile.TemporaryDirectory() as folder:
            store = RecordStore(Path(folder))
            with (mock.patch('rehab_records.live.load_pose_runtime', return_value=(self.cv2, None, b'm', 'hash')),
                  mock.patch('rehab_records.live.create_pose_detector', return_value=nullcontext(None)),
                  mock.patch('rehab_records.live.measure_pose', return_value=([pose], 90., None)),
                  mock.patch.object(self.cv2, 'VideoCapture', return_value=capture),
                  mock.patch('rehab_records.live.draw_pose', wraps=draw_pose) as draw):
                result = analyse_camera(1, backend=BACKENDS[0], side='left', subject_id='synthetic-full-pose',
                                        settings=KneeSettings(settle_ms=0), max_frames=2, progress=updates.append,
                                        save_video_dir=store.sessions_dir, record_id='full-pose-live')
            self.assertTrue(draw.call_args.kwargs['full_body'])
            self.assertTrue(updates)
            self.assertEqual(len(result.trace[0]['pose_points']), 33)
            self.assertIsNone(result.trace[0]['pose_points'][13])
            self.assertEqual(result.trace[0]['pose_points'][32], [pose[32].x, pose[32].y])
            store.append(result.record)
            store.save_session_evidence(result)
            restored, _ = store.load_session_review('full-pose-live')
            self.assertEqual(restored.trace, result.trace)
            validate_analysis(restored)

    def test_live_capture_saves_video_and_trace_compatible_with_review_decoder(self):
        capture = self._fake_capture()
        measurements = [([[]], angle, "keypoints_missing") for angle in (90.0, 120.0, 160.0, 160.0, 90.0, 90.0)]
        with tempfile.TemporaryDirectory() as folder:
            sessions_dir = Path(folder) / "sessions"
            with mock.patch("rehab_records.live.load_pose_runtime", return_value=(self.cv2, None, b"m", "hash")), \
                 mock.patch("rehab_records.live.create_pose_detector", return_value=nullcontext(None)), \
                 mock.patch("rehab_records.live.measure_pose", side_effect=measurements), \
                 mock.patch.object(self.cv2, "VideoCapture", return_value=capture):
                result = analyse_camera(
                    1, backend=BACKENDS[0], side="right", subject_id="live-review-person",
                    settings=KneeSettings(settle_ms=0), max_frames=len(measurements),
                    save_video_dir=sessions_dir, record_id="live-rec-001",
                )
            validate_record(result.record)
            validate_analysis(result)
            self.assertTrue(result.metadata["video_saved"])
            self.assertEqual(len(result.trace), len(measurements))
            video_file = Path(result.video_path)
            self.assertTrue(video_file.is_file())
            self.assertEqual(video_file.parent, sessions_dir / "live-rec-001")
            self.assertEqual(result.metadata["video_sha256"], file_sha256(video_file))
            self.assertEqual(list(sessions_dir.glob(".tmp-*")), [])

            # Verify ReviewDecoder accepts and decodes the live-recorded video cleanly.
            decoder = ReviewDecoder(result, video_file)
            try:
                kind, _ = decoder.results.get(timeout=5)
                self.assertEqual(kind, "ready")
                decoder.request(1, len(measurements) - 1)
                kind, payload = decoder.results.get(timeout=5)
                self.assertEqual(kind, "frame")
                self.assertEqual(payload[1], len(measurements) - 1)
                self.assertTrue(payload[2].startswith(b"\x89PNG"))
            finally:
                decoder.stop.set()
                decoder.thread.join(timeout=2)

            # Persist into RecordStore and reload via one-click review API.
            store = RecordStore(Path(folder))
            store.append(result.record)
            store.save_session_evidence(result)
            self.assertTrue(store.has_session_review("live-rec-001"))
            loaded_analysis, loaded_video = store.load_session_review("live-rec-001")
            self.assertEqual(loaded_video.resolve(), video_file.resolve())
            self.assertEqual(len(loaded_analysis.trace), len(measurements))

            # Deleting record also removes its session directory.
            self.assertTrue(store.delete("live-rec-001"))
            self.assertFalse(store.has_session_review("live-rec-001"))
            self.assertFalse((sessions_dir / "live-rec-001").exists())

    def test_live_error_cleans_up_temporary_video_directory(self):
        capture = self._fake_capture()
        measurements = [([[]], 90.0, "keypoints_missing"), RuntimeError("boom")]
        with tempfile.TemporaryDirectory() as folder:
            sessions_dir = Path(folder) / "sessions"
            with mock.patch("rehab_records.live.load_pose_runtime", return_value=(self.cv2, None, b"m", "hash")), \
                 mock.patch("rehab_records.live.create_pose_detector", return_value=nullcontext(None)), \
                 mock.patch("rehab_records.live.measure_pose", side_effect=measurements), \
                 mock.patch.object(self.cv2, "VideoCapture", return_value=capture):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    analyse_camera(
                        1, backend=BACKENDS[0], side="right", subject_id="live-err",
                        settings=KneeSettings(settle_ms=0), max_frames=2,
                        save_video_dir=sessions_dir, record_id="live-err-001",
                    )
            self.assertEqual(list(sessions_dir.glob("*")), [])

    def test_discarded_camera_session_removes_saved_video_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            sessions_dir = Path(folder) / "sessions"
            rec_dir = sessions_dir / "live-cancel-1"
            rec_dir.mkdir(parents=True)
            (rec_dir / "session.mp4").write_bytes(b"fake")

            session = CameraSession.__new__(CameraSession)
            session.save_video_dir = sessions_dir
            session.record_id = "live-cancel-1"
            session.previews = mock.Mock(wraps=queue.Queue())
            session.completed = mock.Mock(wraps=queue.Queue())
            session.previews.close = mock.Mock()
            session.completed.close = mock.Mock()
            session.stop_event = threading.Event()
            session.process = mock.Mock()
            session.process.is_alive.return_value = False
            session.deadline = time.monotonic() + 45
            session.stop_at = None
            session.forced_error = None
            session.pending = None
            session.discard = False
            session.done = False
            session.completed.put(("dummy", None))
            session.stop(discard=True)
            _, outcome = session.poll()
            self.assertEqual(outcome, (None, None))
            self.assertFalse(rec_dir.exists())


class OneClickReviewGuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = RecordStore(Path(self.temp.name))
        self.app = RehabMVP(self.root, store=self.store)
        self.addCleanup(self.app.close)

    def wait_viewer(self):
        deadline = time.monotonic() + 5
        while self.app.viewer.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.app.viewer.busy)
        self.root.update()

    def test_tab2_review_button_and_live_dialog_review_wire_to_store(self):
        self.wait_viewer()
        viewer = self.app.viewer
        self.assertTrue(viewer.review_button.instate(["disabled"]))

        video_file = Path(self.temp.name) / "external.mp4"
        video_file.write_bytes(b"sample-video-bytes")
        sha = file_sha256(video_file)
        record = dict(
            schema_version=SCHEMA_VERSION,
            record_id="live-gui-rev-1",
            session_id="sess-gui-rev-1",
            subject_id="patient-rev",
            source=dict(kind="model", reference="mocked live"),
            started_at="2026-12-13T12:00:00+08:00",
            exercise="knee_extension",
            sides=["right"],
            status="ok",
            duration_ms=2000,
            events=[dict(kind="complete", side="right", start_ms=200, end_ms=1800, reason=None)],
            summaries=[dict(side="right", confirmed_complete=1, partial=0, gap_segments=0,
                            actual_complete_total=1, min_angle_deg=90.0, max_angle_deg=160.0, rom_deg=70.0)],
            error=None,
        )
        trace = [
            dict(time_ms=0, angle_deg=90.0, reason=None, phase="起始位"),
            dict(time_ms=500, angle_deg=160.0, reason=None, phase="已達目標"),
        ]
        metadata = dict(source_label="即時鏡頭 1／MSMF", video_sha256=sha, decoded_frames=2, video_filename="external.mp4")
        analysis = VideoAnalysis(record, metadata, trace, str(video_file))

        # Open LiveDialog and verify save_video_dir points to store.sessions_dir.
        ld = viewer.open_live(exercise="knee_extension")
        self.assertEqual(Path(ld.save_video_dir), self.store.sessions_dir)
        self.assertTrue(ld.review_button.instate(["disabled"]))
        ld.close()

        # Accept analysis -> saved to store + evidence saved -> Tab 02 review button enabled.
        viewer.accept_live(analysis)
        self.assertTrue(self.store.has_session_review("live-gui-rev-1"))
        self.assertTrue(viewer.review_button.instate(["!disabled"]))

        # Clear in-memory cache and reload from disk store -> one-click review still works!
        viewer.session_analyses.clear()
        viewer.load_store()
        self.wait_viewer()
        self.assertTrue(viewer.review_button.instate(["!disabled"]))
        with mock.patch("rehab_records.review.ReviewWindow") as rw:
            rw.return_value.winfo_exists.return_value = False
            viewer.review_button.invoke()
            rw.assert_called_once()
            self.assertEqual(Path(rw.call_args.kwargs["video_path"]).resolve(), video_file.resolve())


if __name__ == "__main__":
    unittest.main()
