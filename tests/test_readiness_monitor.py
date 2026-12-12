"""No native windows, clicks, app launches or cameras: controller/state tests."""

from collections import deque
import queue
import time
import unittest
from unittest import mock

from rehab_records.mvp import RehabMVP
from rehab_records.gui import EXERCISE_NAMES, RecordViewer
from rehab_records.preparation import ReadinessState

CONTEXT = ('knee_extension', ('right',))


def report(ready=True, side='right'):
    return dict(side=side, eligible=ready, stable=ready, frame_age_ms=50,
                checks=[{'status': 'candidate' if ready else 'unknown'},
                        {'status': 'unknown'}, {'status': 'candidate' if ready else 'adjust'}])


class Value:
    def __init__(self, value): self.value = value
    def get(self): return self.value
    def set(self, value): self.value = value


class Session:
    def __init__(self, **options):
        self.options = options
        self.stop_at = None
        self.outcomes = deque()

    def poll(self):
        return self.outcomes.popleft() if self.outcomes else (None, None)

    def stop(self, discard=False):
        self.stop_at = time.monotonic()


def controller():
    app = RehabMVP.__new__(RehabMVP)
    app.root = mock.Mock()
    app.readiness = ReadinessState()
    app.precheck_session = None
    app.precheck_opening = False
    app.precheck_connected = False
    app.precheck_generation = 0
    app.precheck_results = queue.Queue()
    app.precheck_transition = None
    app.precheck_closing = False
    app.precheck_photo = None
    app.precheck_poll_id = 'poll'
    app.running = False
    app.check_mode = Value('auto')
    app.exercise = Value(EXERCISE_NAMES['knee_extension'])
    app.side = Value('本人右側')
    app.subject = Value('synthetic-controller-test')
    app.stamp = Value('2026-12-12T12:00:00+08:00')
    app.precheck_index = Value('1')
    app.contact_confirmed = Value(False)
    app.checks = [Value('未核對') for _ in range(3)]
    app.auto_status = [Value('未知／等待影像') for _ in range(3)]
    app.message, app.precheck_text, app.preview_caption = Value(''), Value(''), Value('')
    app.precheck_button = mock.Mock()
    app.precheck_index_box = mock.Mock()
    app.contact_button = mock.Mock()
    app.check_boxes = [mock.Mock() for _ in range(3)]
    app.auto_labels = [mock.Mock() for _ in range(3)]
    app.canvas = mock.Mock()
    app.demo_frame = mock.Mock()
    app.canvas.winfo_width.return_value = 600
    app.canvas.winfo_height.return_value = 220
    app.viewer = mock.Mock(busy=False, video_dialog=None, live_dialog=None, records=[])
    return app


class ReadinessTests(unittest.TestCase):
    def test_ready_image_still_requires_explicit_contact_confirmation(self):
        state = ReadinessState();state.update(report(), CONTEXT, 10)
        self.assertTrue(state.image_ready(CONTEXT, 10.5))
        self.assertFalse(state.can_train(CONTEXT, 10.5, False))
        self.assertTrue(state.can_train(CONTEXT, 10.5, True))

    def test_expiry_context_change_and_old_frame_all_invalidate(self):
        state=ReadinessState();state.update(report(),CONTEXT,10)
        self.assertFalse(state.can_train(CONTEXT,12.1,True))
        self.assertEqual(state.labels(CONTEXT,12.1), ['未知／等待影像']*3)
        self.assertFalse(state.can_train(('knee_extension',('left',)),10.1,True))
        self.assertFalse(state.update(dict(report(),frame_age_ms=2001),CONTEXT,11))
        self.assertIsNone(state.report)
        self.assertFalse(state.update(report(side='left'),CONTEXT,12))

    def test_person_lost_or_unstable_cannot_be_ready(self):
        state=ReadinessState();state.update(report(),CONTEXT,10)
        state.update(report(False),CONTEXT,10.5)
        self.assertFalse(state.can_train(CONTEXT,10.5,True))
        state.update(dict(report(),stable=False),CONTEXT,11)
        self.assertFalse(state.can_train(CONTEXT,11,True))
        state.invalidate('camera stopped')
        self.assertFalse(state.current(CONTEXT,11))

    def test_late_delivery_cannot_make_old_observation_fresh(self):
        state=ReadinessState()
        self.assertFalse(state.update(dict(report(),observed_at=10),CONTEXT,13))
        self.assertFalse(state.update(dict(report(),observed_at=15),CONTEXT,13))
        self.assertTrue(state.update(dict(report(),observed_at=12),CONTEXT,13))
        self.assertFalse(state.current(CONTEXT,14.1))

    def test_explanation_keeps_each_failure_reason_and_rejects_stale_details(self):
        state=ReadinessState()
        sample=report(False)
        messages=['椅子可能遮擋', '遠側腳部缺漏', '活動側膝部不可見']
        for check,message in zip(sample['checks'],messages):check['message']=message
        state.update(sample,CONTEXT,10)
        for message in messages:self.assertIn(message,state.explanation(CONTEXT,10.5))
        self.assertNotIn(messages[0],state.explanation(CONTEXT,13))
        self.assertIn('逾時',state.explanation(CONTEXT,13))


class MonitorControllerTests(unittest.TestCase):
    def test_each_preview_updates_main_page_without_return_or_adopt(self):
        app=controller();session=Session();app.precheck_session=session
        session.outcomes.append((dict(png=b'test',preparation=report()),None))
        image=mock.Mock();image.width.return_value=720;image.height.return_value=360
        with mock.patch('rehab_records.mvp.tk.PhotoImage',return_value=image):
            app.poll_precheck()
        self.assertEqual(app.auto_status[0].get(),'影像相符')
        self.assertEqual(app.auto_status[1].get(),'無法確認')
        self.assertEqual(app.checks[0].get(),'未核對')
        app.viewer.open_live.assert_not_called()
        app.root.after_idle.assert_not_called()
        self.assertEqual(app.viewer.records,[])

    def test_even_ready_and_confirmed_does_not_auto_start_training(self):
        app=controller();app.precheck_session=Session()
        app.receive_precheck(report());app.contact_confirmed.set(True)
        app.poll_precheck()
        self.assertTrue(app.prepared())
        app.viewer.open_live.assert_not_called()
        self.assertIsNone(app.precheck_transition)

    def test_unknown_states_show_live_reasons_without_unlocking_training(self):
        app=controller();app.precheck_session=Session()
        sample=report(False)
        for check in sample['checks']:check['message']='合成遮擋原因'
        app.receive_precheck(sample);app.poll_precheck()
        self.assertIn('合成遮擋原因',app.preview_caption.get())
        self.assertFalse(app.prepared())
        app.viewer.open_live.assert_not_called()

    def test_missing_or_expired_data_clears_previous_contact_confirmation(self):
        app=controller();app.receive_precheck(report());app.contact_confirmed.set(True)
        app.receive_precheck(report(False))
        self.assertFalse(app.contact_confirmed.get())
        app.receive_precheck(report());app.contact_confirmed.set(True)
        app.readiness.received_at=time.monotonic()-3
        app.poll_precheck()
        self.assertFalse(app.contact_confirmed.get())
        self.assertFalse(app.prepared())

    def test_operator_start_waits_for_camera_release_then_starts_analysis(self):
        app=controller();app.precheck_session=Session()
        focus=[.1,.1,.9,.9]
        app.receive_precheck(dict(report(),focus_region=focus));app.contact_confirmed.set(True)
        session=app.precheck_session
        app.start_live()
        self.assertIsNotNone(session.stop_at)
        app.viewer.open_live.assert_not_called()
        dialog=mock.Mock()
        dialog.values={key:Value('') for key in ('subject','side','index')}
        dialog.confirmed=Value(False)
        app.viewer.open_live.side_effect=lambda:setattr(app.viewer,'live_dialog',dialog)
        session.outcomes.append((None,(None,None)))
        app.poll_precheck()
        app.viewer.open_live.assert_called_once()
        app.root.after_idle.assert_called_once_with(dialog.start)
        self.assertEqual(dialog.values['subject'].get(),'synthetic-controller-test')
        self.assertTrue(dialog.confirmed.get())
        self.assertEqual(dialog.focus_region,focus)
        self.assertEqual(app.viewer.records,[])

    def test_stop_error_cancels_pending_training(self):
        app=controller();app.precheck_session=Session()
        app.receive_precheck(report());app.contact_confirmed.set(True);app.start_live()
        app.precheck_session.outcomes.append((None,(None,'driver timeout')))
        app.poll_precheck()
        app.viewer.open_live.assert_not_called()
        self.assertIsNone(app.precheck_transition)
        self.assertIn('driver timeout',app.message.get())

    def test_video_entry_waits_for_camera_release_and_keeps_video_confirmation(self):
        app=controller();app.precheck_session=Session()
        app.receive_precheck(report());app.contact_confirmed.set(True)
        session=app.precheck_session
        app.start_video()
        self.assertIsNotNone(session.stop_at)
        app.viewer.open_video.assert_not_called()
        dialog=mock.Mock()
        dialog.values={key:Value('') for key in ('subject','side','started_at')}
        dialog.confirmed=Value(True)
        app.viewer.open_video.side_effect=lambda:setattr(app.viewer,'video_dialog',dialog)
        session.outcomes.append((None,(None,None)))
        app.poll_precheck()
        app.viewer.open_video.assert_called_once()
        self.assertEqual(dialog.values['started_at'].get(),app.stamp.get())
        self.assertFalse(dialog.confirmed.get())
        app.root.after_idle.assert_not_called()

    def test_new_analysis_dialog_cancels_pending_training_handoff(self):
        app=controller();app.receive_precheck(report());app.contact_confirmed.set(True)
        app.start_live()
        app.viewer.live_dialog=mock.Mock()
        app.finish_precheck_transition()
        app.viewer.open_live.assert_not_called()
        app.root.after_idle.assert_not_called()
        self.assertIsNone(app.precheck_transition)

    def test_cancelled_or_old_launch_callback_never_opens_camera(self):
        app=controller();app.precheck_opening=True;app.precheck_generation=5
        app.stop_precheck()
        app.precheck_results.put((5,CONTEXT,1,None))
        with mock.patch('rehab_records.mvp.CameraSession') as factory:
            app.poll_precheck()
        factory.assert_not_called()

    def test_camera_open_starts_monitor_in_background_without_training(self):
        app=controller()
        with mock.patch('rehab_records.mvp.launch_camo',return_value='sent'), \
             mock.patch('rehab_records.mvp.CameraSession',side_effect=Session) as factory:
            app.start_precheck()
            end=time.monotonic()+2
            while app.precheck_results.empty() and time.monotonic()<end: time.sleep(.01)
            app.poll_precheck()
        factory.assert_called_once_with(index=1,backend=mock.ANY,side='right',subject_id='preparation-preview',preparation=True)
        self.assertIsNotNone(app.precheck_session)
        app.viewer.open_live.assert_not_called()

    def test_launch_error_has_unknown_status_and_no_record(self):
        app=controller();app.precheck_opening=True;app.precheck_generation=5
        app.precheck_results.put((5,CONTEXT,1,'not installed'))
        app.poll_precheck()
        self.assertIsNone(app.precheck_session)
        self.assertTrue(all(v.get()=='未知／等待影像' for v in app.auto_status))
        self.assertIn('not installed',app.message.get())
        self.assertFalse(app.viewer.records)

    def test_manual_fallback_still_requires_three_checks(self):
        app=controller();app.check_mode.set('manual')
        self.assertFalse(app.prepared())
        for value in app.checks:value.set('已核對')
        self.assertTrue(app.prepared())

    def test_switching_side_cancels_monitor_and_clears_readiness(self):
        app=controller();session=Session();app.precheck_session=session
        app.receive_precheck(report());app.contact_confirmed.set(True)
        app.side.set('本人左側');app.change_side()
        self.assertIsNotNone(session.stop_at)
        self.assertIsNone(app.readiness.report)
        self.assertFalse(app.contact_confirmed.get())

    def test_training_request_expires_if_camera_release_takes_too_long(self):
        app=controller();app.receive_precheck(report());app.contact_confirmed.set(True)
        app.start_live();app.precheck_transition['requested']=time.monotonic()-9
        app.finish_precheck_transition()
        app.viewer.open_live.assert_not_called()
        self.assertIn('逾時',app.message.get())

    def test_close_waits_for_worker_without_starting_training(self):
        app=controller();session=Session();app.precheck_session=session
        app.close()
        app.viewer.close.assert_not_called()
        self.assertTrue(app.precheck_closing)
        session.outcomes.append((None,(None,None)))
        app.poll_precheck();app.close()
        app.viewer.close.assert_called_once()
        app.viewer.open_live.assert_not_called()

    def test_other_analysis_entry_cannot_open_while_monitor_owns_camera(self):
        app=controller()
        self.assertTrue(app.camera_available())
        app.precheck_session=Session()
        self.assertFalse(app.camera_available())
        view=mock.Mock()
        view.analysis_gate=app.camera_available
        for operation in (RecordViewer.open_live, RecordViewer.open_video):
            operation(view)
            self.assertIn('準備頁',view.feedback.set.call_args.args[0])


if __name__=='__main__':unittest.main()
