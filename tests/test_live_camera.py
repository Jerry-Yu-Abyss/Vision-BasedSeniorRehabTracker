"""Live capture failure boundaries and GUI lifecycle without requiring a camera."""

from contextlib import nullcontext
import json
import multiprocessing
import queue
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records import validate_record
from rehab_records.gui import EXAMPLES, RecordViewer
from rehab_records import load_records
from rehab_records.knee import KneeSettings
from rehab_records.live import BACKENDS, CameraSession, FrameHealth, PreviewSlot, analyse_camera, put_latest
from rehab_records.video import VideoAnalysis, measure_pose


class HealthTests(unittest.TestCase):
    def test_black_output_rejected_and_recovery_resets_timer(self):
        health = FrameHealth()
        health.check(b'black', 0, True)
        health.check(b'visible', 1, False)
        health.check(b'black', 2, True)
        with self.assertRaisesRegex(RuntimeError, '黑畫面'):
            health.check(b'black', 4, True)

    def test_frozen_output_is_distinct_from_no_person(self):
        health = FrameHealth()
        health.check(b'still image', 0, False)
        with self.assertRaisesRegex(RuntimeError, '完全相同'):
            health.check(b'still image', 5, False)

    def test_preview_backpressure_keeps_latest(self):
        channel = queue.Queue(maxsize=1)
        put_latest(channel, 'old')
        put_latest(channel, 'latest')
        self.assertEqual(channel.get_nowait(), 'latest')

    def test_invalid_input_does_not_load_runtime(self):
        for index in (-1, True, '1'):
            with mock.patch('rehab_records.live.load_pose_runtime') as runtime:
                with self.assertRaises(ValueError):
                    analyse_camera(index, side='right', subject_id='test')
                runtime.assert_not_called()

    def test_shared_preview_overwrites_and_never_waits_for_locked_slot(self):
        slot = PreviewSlot(multiprocessing.get_context('spawn'))
        slot.put_nowait({'frame': 1})
        slot.put_nowait({'frame': 2})
        self.assertEqual(slot.get_nowait(), {'frame': 2})
        slot.lock.acquire()
        try:
            with self.assertRaises(queue.Empty):
                slot.get_nowait()
        finally:
            slot.lock.release()


class PipelineTests(unittest.TestCase):
    def setUp(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest('Optional camera packages unavailable')
        self.cv2, self.np = cv2, np
        self.capture = mock.Mock()
        self.capture.isOpened.return_value = True
        self.serial = 0

        def read():
            time.sleep(.01)
            self.serial += 1
            return True, np.full((120, 160, 3), 1 + self.serial % 200, dtype=np.uint8)
        self.capture.read.side_effect = read

    def run_camera(self, measurements, **kwargs):
        with mock.patch('rehab_records.live.load_pose_runtime', return_value=(self.cv2, None, b'model', 'test-hash')), \
             mock.patch('rehab_records.live.create_pose_detector', return_value=nullcontext(None)), \
             mock.patch('rehab_records.live.measure_pose', side_effect=measurements), \
             mock.patch.object(self.cv2, 'VideoCapture', return_value=self.capture):
            return analyse_camera(1, backend=BACKENDS[0], side='right', subject_id='synthetic-live',
                settings=KneeSettings(settle_ms=0), max_frames=len(measurements), **kwargs)

    def test_complete_cycle_reuses_counter_and_validates_record(self):
        result = self.run_camera([([[]], angle, 'keypoints_missing') for angle in (90, 120, 160, 90)])
        validate_record(result.record)
        self.assertEqual(result.record['summaries'][0]['confirmed_complete'], 1)
        self.assertEqual(result.record['status'], 'ok')
        self.assertEqual(result.metadata['counter_version'], 'knee-rule-0.2')
        self.assertEqual(result.metadata['timestamp_basis'], 'capture_monotonic_ms')
        self.assertFalse(result.metadata['video_saved'])
        self.assertEqual(result.trace, [])
        self.assertIsNone(result.video_path)
        self.capture.release.assert_called_once()

    def test_no_person_never_becomes_normal_zero_and_preview_is_encoded(self):
        updates = []
        result = self.run_camera([([], None, 'no_detection')] * 4, progress=updates.append)
        self.assertEqual(result.record['status'], 'no_detection')
        self.assertIsNone(result.record['summaries'])
        self.assertEqual(result.record['events'], [])
        self.assertTrue(updates[0]['png'].startswith(b'\x89PNG'))
        self.assertEqual(updates[0]['reason'], 'no_detection')

    def test_missing_keypoints_break_attempt_and_preserve_unknown_total(self):
        result = self.run_camera([([[]], 90, 'keypoints_missing'), ([[]], 120, 'keypoints_missing'),
            ([], None, 'no_detection'), ([[]], 90, 'keypoints_missing')])
        self.assertEqual(result.record['status'], 'limited')
        self.assertEqual(result.record['summaries'][0]['confirmed_complete'], 0)
        self.assertIsNone(result.record['summaries'][0]['actual_complete_total'])

    def test_open_and_read_errors_release_device_without_record(self):
        self.capture.isOpened.return_value = False
        with self.assertRaisesRegex(RuntimeError, '無法開啟'):
            self.run_camera([([], None, 'no_detection')])
        self.capture.release.assert_called_once()
        self.capture.reset_mock()
        self.capture.isOpened.return_value = True
        self.capture.read.side_effect = [(False, None)]
        with self.assertRaisesRegex(RuntimeError, '中斷'):
            self.run_camera([([], None, 'no_detection')])
        self.capture.release.assert_called_once()

    def test_inference_error_releases_camera(self):
        with self.assertRaisesRegex(RuntimeError, 'inference failed'):
            self.run_camera([RuntimeError('inference failed')])
        self.capture.release.assert_called_once()

    def test_cancelled_before_start_does_not_open_camera(self):
        stop = threading.Event()
        stop.set()
        with mock.patch('rehab_records.live.load_pose_runtime') as runtime:
            self.assertIsNone(analyse_camera(side='right', subject_id='test', stop=stop))
        runtime.assert_not_called()

    def test_shared_pose_measurement_uses_geometry_and_rejects_multiple_people(self):
        from types import SimpleNamespace as Point
        points = [Point(x=.5, y=.5, visibility=1, presence=1) for _ in range(33)]
        points[24].y = .25
        points[28].x = .75
        mp = mock.Mock()
        detector = mock.Mock()
        detector.detect_for_video.return_value.pose_landmarks = [points]
        frame = self.np.ones((120, 160, 3), dtype=self.np.uint8)
        _, angle, _ = measure_pose(self.cv2, mp, detector, frame, 0, 'right', KneeSettings())
        self.assertAlmostEqual(angle, 90)
        detector.detect_for_video.return_value.pose_landmarks = [points, points]
        _, angle, reason = measure_pose(self.cv2, mp, detector, frame, 1, 'right', KneeSettings())
        self.assertIsNone(angle)
        self.assertEqual(reason, 'unreadable_view')


class SessionTests(unittest.TestCase):
    def session(self):
        session = CameraSession.__new__(CameraSession)
        session.previews = mock.Mock(wraps=queue.Queue())
        session.completed = mock.Mock(wraps=queue.Queue())
        session.previews.close = mock.Mock()
        session.completed.close = mock.Mock()
        session.stop_event = threading.Event()
        session.process = mock.Mock()
        session.process.is_alive.return_value = True
        session.process.terminate.side_effect = lambda: setattr(session.process.is_alive, 'return_value', False)
        session.deadline = time.monotonic() + 45
        session.stop_at = None
        session.forced_error = None
        session.pending = None
        session.discard = session.done = False
        return session

    def test_result_waits_for_device_ownership_release(self):
        session = self.session()
        session.completed.put(('result', None))
        self.assertIsNone(session.poll()[1])
        session.process.is_alive.return_value = False
        self.assertEqual(session.poll()[1], ('result', None))
        self.assertTrue(session.done)

    def test_cancellation_discards_already_delivered_result(self):
        session = self.session()
        session.completed.put(('result', None))
        session.stop(discard=True)
        session.process.is_alive.return_value = False
        self.assertEqual(session.poll()[1], (None, None))

    def test_stuck_driver_terminated_and_cannot_create_normal_record(self):
        session = self.session()
        session.stop()
        session.stop_at = time.monotonic() - 4
        _, outcome = session.poll()
        session.process.terminate.assert_called_once()
        self.assertIsNone(outcome[0])
        self.assertIn('未回應停止', outcome[1])

    def test_missing_heartbeat_stops_worker(self):
        session = self.session()
        session.deadline = time.monotonic() - 1
        session.poll()
        self.assertTrue(session.stop_event.is_set())
        self.assertTrue(session.discard)
        self.assertIn('逾時', session.forced_error)


class FakeSession:
    def __init__(self, **options):
        self.options = options
        self.stop_at = None
        self.discard = False
        self.outcome = None

    def stop(self, discard=False):
        self.stop_at = 1
        self.discard |= discard

    def poll(self):
        if self.discard:
            return None, (None, None)
        outcome, self.outcome = self.outcome, None
        return None, outcome


class LiveGuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.root.withdraw()
        self.viewer = RecordViewer(self.root)
        self.addCleanup(self.viewer.close)
        self.viewer.open_live()
        self.dialog = self.viewer.live_dialog
        self.factory = mock.patch('rehab_records.live_view.CameraSession', FakeSession)
        self.factory.start()
        self.addCleanup(self.factory.stop)

    def poll(self):
        self.dialog.after_cancel(self.dialog.poll_id)
        self.dialog.poll()

    def start(self):
        self.dialog.confirmed.set(True)
        self.dialog.start()
        self.assertTrue(self.dialog.running)

    def test_confirmation_and_bad_parameters_do_not_open_device(self):
        self.dialog.start()
        self.assertFalse(self.dialog.running)
        self.assertIn('勾選', self.dialog.message.get())
        self.dialog.confirmed.set(True)
        self.dialog.values['target_angle'].set('nan')
        self.dialog.start()
        self.assertFalse(self.dialog.running)
        self.assertIn('無法開始', self.dialog.message.get())

    def test_failure_preserves_records_and_retry_can_append_valid_result(self):
        self.viewer.set_records(load_records(EXAMPLES / 't8-records.json'), 'test')
        self.start()
        self.viewer.load_path(EXAMPLES / 'states.json')
        self.assertFalse(self.viewer.busy)
        self.dialog.session.outcome = (None, 'camera disconnected')
        self.poll()
        self.assertEqual(len(self.viewer.records), 4)
        self.assertIn('分析失敗', self.dialog.message.get())
        self.start()
        record = load_records(EXAMPLES / 't2.json')[0]
        record['record_id'] = 'synthetic-live-gui-test'
        result = VideoAnalysis(record, {'source_label': 'mocked camera'}, [])
        self.dialog.session.outcome = (result, None)
        self.poll()
        self.assertEqual(len(self.viewer.records), 5)
        self.assertIn('已加入紀錄', self.dialog.message.get())
        self.assertEqual(self.viewer.metrics['actual_complete_total'].get(), '未知')

    def test_close_cancels_instead_of_adding_result_and_allows_reopen(self):
        self.start()
        self.dialog.close()
        self.assertTrue(self.dialog.winfo_exists())
        self.poll()
        self.assertFalse(self.dialog.winfo_exists())
        self.assertFalse(self.viewer.records)
        self.viewer.open_live()
        self.dialog = self.viewer.live_dialog
        self.assertTrue(self.dialog.winfo_exists())

    def test_video_and_live_dialog_cannot_overlap(self):
        self.viewer.open_video()
        self.assertIsNone(self.viewer.video_dialog)
        self.assertIn('先關閉即時', self.viewer.feedback.get())

    def test_controls_fit_default_window(self):
        self.dialog.update()
        self.assertTrue(self.dialog.stop_button.winfo_ismapped())
        self.assertLessEqual(self.dialog.stop_button.winfo_rooty() + self.dialog.stop_button.winfo_height(),
                             self.dialog.winfo_rooty() + self.dialog.winfo_height())


if __name__ == '__main__':
    unittest.main()
