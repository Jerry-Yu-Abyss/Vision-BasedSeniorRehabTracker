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
from rehab_records.elbow import ELBOW_COUNTER_VERSION, ElbowSettings
from rehab_records.gui import EXAMPLES, RecordViewer
from rehab_records import load_records
from rehab_records.knee import COUNTER_VERSION, KneeSettings
from rehab_records.live import BACKENDS, CameraSession, FrameHealth, PreviewSlot, analyse_camera, put_latest
from rehab_records.mvp import demo_record
from rehab_records.trunk import TRUNK_COUNTER_VERSION, TrunkSettings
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

    def test_invalid_focus_region_is_rejected_before_loading_runtime(self):
        for region in (1,[],[False,0,1,1],[.5,0,.4,1],[0,0,float('nan'),1]):
            with self.subTest(region=region), mock.patch('rehab_records.live.load_pose_runtime') as runtime:
                with self.assertRaisesRegex(ValueError,'裁切'):
                    analyse_camera(1,side='left',subject_id='synthetic',focus_region=region)
                runtime.assert_not_called()

    def test_live_rejects_unsupported_exercise_mismatched_settings_and_side_before_runtime(self):
        cases = (
            dict(exercise='walking', side='left', settings=KneeSettings()),
            dict(exercise='elbow_flexion_extension', side='left', settings=KneeSettings()),
            dict(exercise='elbow_flexion_extension', side='both', settings=ElbowSettings()),
            dict(exercise='elbow_flexion_extension', side='left', settings=ElbowSettings(), preparation=True),
            dict(exercise='elbow_flexion_extension', side='left', settings=ElbowSettings(), focus_region=(0, 0, 1, 1)),
            dict(exercise='trunk_side_bend', side='both', settings=KneeSettings()),
            dict(exercise='trunk_side_bend', side='left', settings=TrunkSettings()),
            dict(exercise='trunk_side_bend', side='both', settings=TrunkSettings(), preparation=True),
            dict(exercise='trunk_side_bend', side='both', settings=TrunkSettings(), focus_region=(0, 0, 1, 1)),
            dict(exercise='knee_extension', side='left', settings=ElbowSettings()),
            dict(exercise='knee_extension', side='left', settings=TrunkSettings()),
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), mock.patch('rehab_records.live.load_pose_runtime') as runtime:
                with self.assertRaises(ValueError):
                    analyse_camera(1, subject_id='synthetic', **kwargs)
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
        side = kwargs.pop('side', 'right')
        settings = kwargs.pop('settings', KneeSettings(settle_ms=0))
        with mock.patch('rehab_records.live.load_pose_runtime', return_value=(self.cv2, None, b'model', 'test-hash')), \
             mock.patch('rehab_records.live.create_pose_detector', return_value=nullcontext(None)), \
             mock.patch('rehab_records.live.measure_pose', side_effect=measurements) as measurement, \
             mock.patch.object(self.cv2, 'VideoCapture', return_value=self.capture):
            self.measurement = measurement
            return analyse_camera(1, backend=BACKENDS[0], side=side, subject_id='synthetic-live',
                settings=settings, max_frames=len(measurements), **kwargs)

    def test_complete_cycle_reuses_counter_and_validates_record(self):
        result = self.run_camera([([[]], angle, 'keypoints_missing') for angle in (90, 120, 160, 90)])
        validate_record(result.record)
        self.assertEqual(result.record['summaries'][0]['confirmed_complete'], 1)
        self.assertEqual(result.record['status'], 'ok')
        self.assertEqual(result.metadata['counter_version'], COUNTER_VERSION)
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
        inverted = [Point(x=.5, y=.5, visibility=1, presence=1) for _ in range(33)]
        for i, x, y in ((12, .35, .72), (24, .50, .48), (26, .66, .35), (28, .55, .39)):
            inverted[i].x, inverted[i].y = x, y
        detector.detect_for_video.return_value.pose_landmarks = [inverted]
        _, angle, reason = measure_pose(self.cv2, mp, detector, frame, 2, 'right', KneeSettings())
        self.assertIsNone(angle)
        self.assertEqual(reason, 'keypoints_missing')

    def test_preparation_defaults_to_full_frame_without_crop_thrashing(self):
        from types import SimpleNamespace as Point
        points=[Point(x=.5,y=.5,visibility=1,presence=1) for _ in range(33)]
        for i,x,y in ((12,.5,.2),(24,.5,.5),(26,.75,.5),(28,.75,.9)):
            points[i].x,points[i].y=x,y
        objects=[dict(label='chair',score=.9,box=[.4,.4,.9,1])]
        updates=[]
        with mock.patch('rehab_records.preparation.YoloObjects') as factory:
            factory.return_value.detect.return_value=objects
            self.run_camera([([points],90,'keypoints_missing'),([points],90,'keypoints_missing')],
                            preparation=True,progress=updates.append)
        for call in self.measurement.call_args_list:
            self.assertNotIn('region',call.kwargs)
        self.assertIsNone(updates[0]['preparation']['focus_region'])

    def test_preparation_crop_is_reset_on_loss_before_full_frame_reacquisition(self):
        from types import SimpleNamespace as Point
        points=[Point(x=.5,y=.5,visibility=1,presence=1) for _ in range(33)]
        for i,x,y in ((12,.5,.2),(24,.5,.5),(26,.75,.5),(28,.75,.9)):
            points[i].x,points[i].y=x,y
        objects=[dict(label='chair',score=.9,box=[.4,.4,.9,1])]
        updates=[]
        with mock.patch('rehab_records.preparation.YoloObjects') as factory:
            factory.return_value.detect.return_value=objects
            result=self.run_camera([([points],90,'keypoints_missing'),([],None,'no_detection'),
                                    ([points],90,'keypoints_missing')],preparation=True,use_focus_crop=True,progress=updates.append)
        self.assertNotIn('region',self.measurement.call_args_list[0].kwargs)
        self.assertIn('region',self.measurement.call_args_list[1].kwargs)
        self.assertNotIn('region',self.measurement.call_args_list[2].kwargs)
        self.assertIsNone(updates[1]['preparation']['focus_region'])
        self.assertFalse(updates[1]['preparation']['eligible'])
        self.assertEqual(result['kind'],'preparation')

    def test_cropped_measurement_maps_back_before_angle_calculation(self):
        from types import SimpleNamespace as Point
        from rehab_records.pose_focus import remap_crop_landmarks
        from rehab_records.knee import knee_angle
        points=[Point(x=.4,y=.4,visibility=1,presence=1) for _ in range(33)]
        points[24].x,points[24].y=.2,.25
        points[28].x,points[28].y=.8,.8
        mp=mock.Mock();detector=mock.Mock()
        detector.detect_for_video.return_value.pose_landmarks=[points]
        frame=self.np.ones((120,160,3),dtype=self.np.uint8)
        roi=(10,20,140,100)
        mapped,angle,_=measure_pose(self.cv2,mp,detector,frame,1,'right',KneeSettings(),region=roi)
        expected=knee_angle(remap_crop_landmarks(points,roi,160,120),160,120,'right',.65)
        self.assertAlmostEqual(angle,expected)
        self.assertEqual(mp.Image.call_args.kwargs['data'].shape[:2],(80,130))
        self.assertNotEqual(mapped[0][24].x,points[24].x)

    def test_preview_draws_only_selected_side_and_omits_uncertain_points(self):
        from types import SimpleNamespace as Point
        from rehab_records.live import draw_pose
        points=[Point(x=i/40,y=.5,visibility=1,presence=1) for i in range(33)]
        cv=mock.Mock();frame=self.np.zeros((120,160,3),dtype=self.np.uint8)
        points[25].visibility=.1
        draw_pose(cv,frame,[points],.65,'left')
        self.assertEqual(cv.circle.call_count,5)
        forbidden={(round(points[i].x*160),60) for i in (12,24,25,26,28,30,32)}
        for call in cv.circle.call_args_list:self.assertNotIn(call.args[1],forbidden)

    def test_elbow_live_complete_cycle_and_arm_only_preview(self):
        from types import SimpleNamespace as Point
        from rehab_records.live import draw_pose
        angles = (160, 120, 68, 65, 65, 160)
        result = self.run_camera(
            [([[]], angle, 'keypoints_missing') for angle in angles],
            exercise='elbow_flexion_extension', side='left',
            settings=ElbowSettings(settle_ms=0, hold_ms=1),
        )
        validate_record(result.record)
        self.assertEqual(result.record['exercise'], 'elbow_flexion_extension')
        self.assertEqual(result.record['sides'], ['left'])
        self.assertEqual(result.record['status'], 'ok')
        self.assertEqual(result.record['summaries'][0]['confirmed_complete'], 1)
        self.assertEqual(result.metadata['counter_version'], ELBOW_COUNTER_VERSION)
        self.assertEqual(result.metadata['angle_definition'],
                         '2D pixel shoulder-elbow-wrist inner angle; degrees')
        self.assertEqual(self.measurement.call_args.kwargs['exercise'], 'elbow_flexion_extension')

        points = [Point(x=i / 40, y=.5, visibility=1, presence=1) for i in range(33)]
        cv = mock.Mock()
        frame = self.np.zeros((120, 160, 3), dtype=self.np.uint8)
        draw_pose(cv, frame, [points], .65, 'left', exercise='elbow_flexion_extension')
        self.assertEqual(cv.circle.call_count, 3)
        expected = {(round(points[i].x * 160), 60) for i in (11, 13, 15)}
        self.assertEqual({call.args[1] for call in cv.circle.call_args_list}, expected)

    def test_trunk_live_bilateral_cycles_gap_and_torso_preview(self):
        from types import SimpleNamespace as Point
        from rehab_records.live import draw_pose
        updates = []
        sequence = [
            ([[]], 0, None), ([[]], 22, None), ([[]], 22, None), ([[]], 0, None),
            ([[]], -22, None), ([[]], -22, None), ([[]], 0, None), ([], None, 'no_detection'),
        ]
        result = self.run_camera(
            sequence, exercise='trunk_side_bend', side='both',
            settings=TrunkSettings(settle_ms=0, hold_ms=1), progress=updates.append,
        )
        validate_record(result.record)
        self.assertEqual(result.record['exercise'], 'trunk_side_bend')
        self.assertEqual(result.record['sides'], ['left', 'right'])
        self.assertEqual(result.record['status'], 'limited')
        self.assertEqual([(item['side'], item['confirmed_complete'], item['gap_segments'], item['actual_complete_total'])
                          for item in result.record['summaries']],
                         [('left', 1, 1, None), ('right', 1, 1, None)])
        self.assertEqual(result.metadata['counter_version'], TRUNK_COUNTER_VERSION)
        self.assertTrue(updates and 'complete_by_side' in updates[0])
        self.assertEqual(self.measurement.call_args.kwargs['exercise'], 'trunk_side_bend')

        points = [Point(x=i / 40, y=.3 if i < 20 else .7, visibility=1, presence=1) for i in range(33)]
        cv = mock.Mock()
        frame = self.np.zeros((120, 160, 3), dtype=self.np.uint8)
        draw_pose(cv, frame, [points], .65, 'both', exercise='trunk_side_bend', valid=True)
        self.assertEqual(cv.circle.call_count, 4)
        # Four torso frame edges plus the hip-midpoint to shoulder-midpoint axis line.
        self.assertEqual(cv.line.call_count, 5)
        self.assertEqual(cv.line.call_args_list[0].args[3], (40, 200, 70))

        cv.reset_mock()
        draw_pose(cv, frame, [points], .65, 'both', exercise='trunk_side_bend', valid=False)
        self.assertTrue(all(call.args[3] == (0, 130, 255) for call in cv.line.call_args_list))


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

    def wait_launch(self):
        deadline = time.monotonic() + 3
        while self.dialog.launching and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.dialog.launching)

    def test_camo_launch_background_failure_then_retry_preserves_records(self):
        self.viewer.set_records(load_records(EXAMPLES / 't2.json'), 'test')
        release = threading.Event()
        def fail():
            release.wait(2)
            raise RuntimeError('Camo not installed')
        with mock.patch('rehab_records.live_view.launch_camo', side_effect=fail):
            self.dialog.open_camo()
            self.assertTrue(self.dialog.launching)
            self.assertTrue(self.dialog.start_button.instate(['disabled']))
            self.root.update()  # UI remains responsive while launch is waiting.
            self.dialog.start()
            self.assertFalse(self.dialog.running)
            release.set()
            self.wait_launch()
        self.assertIn('開啟失敗', self.dialog.message.get())
        self.assertEqual(len(self.viewer.records), 1)
        with mock.patch('rehab_records.live_view.launch_camo', return_value='已送出啟動要求'):
            self.dialog.open_camo()
            self.wait_launch()
        self.assertIn('完成配對', self.dialog.message.get())
        self.assertFalse(self.dialog.running)  # Pairing is not inferred from launch.
        self.assertTrue(self.dialog.camo_button.instate(['!disabled']))

    def test_camo_launch_is_blocked_during_camera_analysis(self):
        self.start()
        with mock.patch('rehab_records.live_view.launch_camo') as launch:
            self.dialog.open_camo()
            launch.assert_not_called()
        self.dialog.cancel()
        self.poll()

    def test_elbow_live_dialog_requires_side_and_passes_hold_and_exercise(self):
        self.dialog.close()
        dialog = self.viewer.open_live(exercise='elbow_flexion_extension')
        self.dialog = dialog
        self.assertIsNone(self.viewer.open_live(exercise='trunk_side_bend'))
        self.assertIn('再切換動作', self.viewer.feedback.get())
        self.assertEqual(dialog.values['side'].get(), '')
        dialog.confirmed.set(True)
        dialog.start()
        self.assertFalse(dialog.running)
        self.assertIn('本人左側或右側', dialog.message.get())

        dialog.values['side'].set('本人左側')
        self.assertFalse(dialog.confirmed.get())
        dialog.values['hold_ms'].set('250')
        dialog.confirmed.set(True)
        dialog.start()
        self.assertTrue(dialog.running)
        self.assertEqual(dialog.session.options['exercise'], 'elbow_flexion_extension')
        self.assertEqual(dialog.session.options['side'], 'left')
        self.assertEqual(dialog.session.options['settings'].hold_ms, 250)

        record = demo_record('elbow_flexion_extension', ['left'], 'synthetic-elbow-live',
                             '2026-12-13T00:15:00+08:00', limited=False)
        record['source'] = {'kind': 'model', 'reference': 'mocked live elbow'}
        dialog.session.outcome = (VideoAnalysis(record, {'source_label': '即時鏡頭 1／MSMF'}, []), None)
        self.poll()
        self.assertEqual(len(self.viewer.records), 1)
        self.assertIn('完整 1 次', dialog.metrics.get())
        self.assertIn('屈伸肘', self.viewer.feedback.get())
        dialog.update()
        self.assertLessEqual(dialog.stop_button.winfo_rooty() + dialog.stop_button.winfo_height(),
                             dialog.winfo_rooty() + dialog.winfo_height())

    def test_trunk_live_dialog_passes_mirror_and_renders_bilateral_metrics(self):
        self.dialog.close()
        dialog = self.viewer.open_live(exercise='trunk_side_bend')
        self.dialog = dialog
        dialog.confirmed.set(True)
        dialog.mirrored.set(True)
        self.assertFalse(dialog.confirmed.get())
        dialog.values['left_target_angle'].set('18')
        dialog.values['right_target_angle'].set('20')
        dialog.values['hold_ms'].set('250')
        dialog.confirmed.set(True)
        dialog.start()
        self.assertTrue(dialog.running)
        self.assertEqual(dialog.session.options['exercise'], 'trunk_side_bend')
        self.assertEqual(dialog.session.options['side'], 'both')
        settings = dialog.session.options['settings']
        self.assertTrue(settings.mirrored)
        self.assertEqual((settings.left_target_angle, settings.right_target_angle, settings.hold_ms), (18.0, 20.0, 250))

        preview_png = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
                       b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01'
                       b'\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82')
        preview = dict(png=preview_png, time_ms=2500, angle=18.5, phase='已達標，等待回中',
                       reason=None, complete=1, complete_by_side={'left': 1, 'right': 0}, fps=24.0)
        with mock.patch.object(dialog.session, 'poll', return_value=(preview, None)):
            self.poll()
        self.assertIn('側彎角 本人左側 18.5°', dialog.metrics.get())
        self.assertIn('左 1 次／右 0 次', dialog.metrics.get())

        record = demo_record('trunk_side_bend', ['left', 'right'], 'synthetic-trunk-live',
                             '2026-12-13T00:15:00+08:00', limited=False)
        record['source'] = {'kind': 'model', 'reference': 'mocked live trunk'}
        dialog.session.outcome = (VideoAnalysis(record, {'source_label': '即時鏡頭 1／MSMF'}, []), None)
        self.poll()
        self.assertIn('本人左側 完整 1', dialog.metrics.get())
        self.assertIn('本人右側 完整 1', dialog.metrics.get())
        dialog.update()
        self.assertLessEqual(dialog.stop_button.winfo_rooty() + dialog.stop_button.winfo_height(),
                             dialog.winfo_rooty() + dialog.winfo_height())


if __name__ == '__main__':
    unittest.main()
