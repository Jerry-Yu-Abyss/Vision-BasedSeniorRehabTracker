"""Independent geometry and preparation-review boundaries; no camera required."""

from pathlib import Path
from types import SimpleNamespace as Point
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records.preparation import PreparationTracker, YoloObjects, assess_preparation, MODEL_PATH
from rehab_records.mvp import RehabMVP


def scene():
    points = [Point(x=.5, y=.5, presence=1, visibility=1) for _ in range(33)]
    for index, x, y in ((11,.5,.2),(23,.5,.5),(25,.75,.5),(27,.75,.9),
                         (12,.52,.2),(24,.52,.5),(26,.77,.5),(28,.77,.9),
                         (29,.73,.91),(31,.79,.91),(30,.75,.91),(32,.81,.91)):
        points[index].x, points[index].y = x, y
    objects = [dict(label='person', score=.9, box=[.2,.1,.95,1]),
               dict(label='chair', score=.8, box=[.4,.4,.9,1])]
    return objects, points


def sample_report():
    objects, points = scene()
    report, _ = assess_preparation(objects, [points], 640, 480, 'left')
    return dict(report, kind='preparation', stable=True)


class GeometryTests(unittest.TestCase):
    def test_visible_seated_geometry_never_confirms_contact(self):
        objects, points = scene()
        report, selected = assess_preparation(objects, [points], 640, 480, 'left')
        self.assertTrue(report['eligible'])
        self.assertAlmostEqual(report['angle_deg'], 90)
        self.assertEqual(report['checks'][1]['status'], 'review')
        self.assertIn('人工確認', report['checks'][1]['message'])
        self.assertEqual(len(selected), 1)
        self.assertNotIn('已核對', str(report))

    def test_straight_knee_occlusion_and_missing_chair_are_not_eligible(self):
        objects, points = scene()
        points[27].x, points[27].y = .95,.5
        report, _ = assess_preparation(objects, [points], 640, 480, 'left')
        self.assertEqual(report['checks'][2]['status'], 'adjust')
        self.assertFalse(report['eligible'])
        points[25].visibility = .1
        report, _ = assess_preparation(objects, [points], 640, 480, 'left')
        self.assertEqual(report['checks'][2]['status'], 'unknown')
        objects, points = scene()
        report, _ = assess_preparation(objects[:1], [points], 640, 480, 'left')
        self.assertFalse(report['eligible'])

    def test_yolo_people_and_tv_are_ignored_and_pose_association_is_unique(self):
        objects, points = scene()
        objects += [dict(label='tv',score=.9,box=[0,0,1,1]),
                    dict(label='person',score=.9,box=[0,0,1,1])]
        report, selected = assess_preparation(objects,[points],640,480,'left')
        self.assertTrue(report['eligible'])
        self.assertEqual(len(selected),1)
        self.assertNotIn('person_count',report)
        report, selected = assess_preparation(objects,[points,points],640,480,'left')
        self.assertFalse(report['eligible']);self.assertEqual(selected,[])

    def test_unmatched_pose_and_small_screen_pose_are_not_selected(self):
        from copy import deepcopy
        objects, points = scene()
        tiny=deepcopy(points)
        for point in tiny:point.x=.6;point.y=.45+(point.y-.5)*.1
        report, selected=assess_preparation(objects,[points,tiny],640,480,'left')
        self.assertTrue(report['eligible']);self.assertEqual(selected,[points])
        points[23].x=.05
        report, selected=assess_preparation(objects,[points],640,480,'left')
        self.assertFalse(report['eligible']);self.assertEqual(selected,[])

    def test_relative_height_never_reports_centimetres_or_ground_contact(self):
        objects, points=scene()
        report,_=assess_preparation(objects,[points],640,480,'left')
        self.assertEqual(report['chair_fit']['status'],'candidate')
        self.assertIsNone(report['chair_fit']['height_cm'])
        self.assertIn('人工',report['chair_fit']['message'])
        points[23].y=.2;points[11].y=.05
        report,_=assess_preparation(objects,[points],640,480,'left')
        self.assertFalse(report['eligible'])

    def test_occluded_far_foot_is_reported_separately(self):
        objects,points=scene();points[28].visibility=.1
        report,_=assess_preparation(objects,[points],640,480,'left')
        self.assertEqual(report['checks'][1]['status'],'review')
        self.assertIn('另一側可能被遮擋',report['checks'][1]['message'])
        points[31].visibility=.1
        report,_=assess_preparation(objects,[points],640,480,'left')
        self.assertEqual(report['chair_fit']['status'],'unknown')
        self.assertFalse(report['eligible'])

    def test_foot_position_mismatch_cannot_be_chair_height_evidence(self):
        objects,points=scene();points[31].y=.2
        report,_=assess_preparation(objects,[points],640,480,'left')
        self.assertEqual(report['chair_fit']['status'],'unknown')
        self.assertFalse(report['eligible'])

    def test_relative_high_and_low_are_tentative_and_missing_scale_stays_unknown(self):
        from rehab_records.preparation import relative_chair_fit
        _,points=scene()
        points[23].y=.3
        high=relative_chair_fit(points,640,480,'left',.65)
        self.assertEqual(high['status'],'adjust');self.assertIn('可能偏高',high['message'])
        points[23].y=.7
        low=relative_chair_fit(points,640,480,'left',.65)
        self.assertEqual(low['status'],'adjust');self.assertIn('可能偏低',low['message'])
        points[27].y=points[25].y
        self.assertEqual(relative_chair_fit(points,640,480,'left',.65)['status'],'unknown')

    def test_inverted_pose_and_cropped_head_diagnostics(self):
        objects, points = scene()
        points[0].visibility = .1
        report, _ = assess_preparation(objects, [points], 640, 480, 'left')
        self.assertEqual(report['framing_diagnostic']['status'], 'review')
        self.assertIn('頭頂', report['framing_diagnostic']['message'])
        # Inverted skeleton (legs above shoulders) must be rejected as unknown.
        objects, inv = scene()
        inv[11].y, inv[23].y, inv[25].y, inv[27].y = .85, .55, .35, .40
        report, selected = assess_preparation(objects, [inv], 640, 480, 'left')
        self.assertEqual(selected, [])
        self.assertFalse(report['eligible'])
        self.assertEqual(report['checks'][0]['status'], 'unknown')

    def test_stability_resets_after_missing_or_long_gap(self):
        report = sample_report(); tracker = PreparationTracker()
        self.assertFalse(tracker.update(report, 0)['stable'])
        self.assertFalse(tracker.update(report, 800)['stable'])
        self.assertTrue(tracker.update(report, 1600)['stable'])
        self.assertFalse(tracker.update(dict(report,eligible=False),1700)['stable'])
        self.assertFalse(tracker.update(report,3500)['stable'])
        with self.assertRaises(ValueError): tracker.update(report,3500)


class YoloModelTests(unittest.TestCase):
    def test_decoder_only_emits_chairs_even_with_person_and_tv_predictions(self):
        try: import cv2,numpy as np
        except ImportError:self.skipTest('Optional OpenCV unavailable')
        detector=YoloObjects.__new__(YoloObjects)
        detector.cv2,detector.np=cv2,np
        detector.grid=np.zeros((8400,2));detector.stride=np.ones((8400,1))
        output=np.zeros((1,8400,85),dtype=np.float32)
        for i,label in enumerate((0,56,62)):
            output[0,i,:4]=[100+150*i,100,4,4]
            output[0,i,4]=1;output[0,i,5+label]=.9
        detector.net=mock.Mock();detector.net.forward.return_value=output
        self.assertEqual([obj['label'] for obj in detector.detect(np.zeros((640,640,3),dtype=np.uint8))],['chair'])

    def test_missing_and_wrong_model_fail_before_inference(self):
        try: import cv2
        except ImportError: self.skipTest('Optional OpenCV unavailable')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'model.onnx'
            with self.assertRaisesRegex(ValueError,'缺少'): YoloObjects(cv2,path)
            path.write_bytes(b'invalid model')
            with self.assertRaisesRegex(ValueError,'SHA-256'): YoloObjects(cv2,path)

    def test_real_pinned_model_accepts_blank_input_without_people(self):
        try: import cv2, numpy as np
        except ImportError: self.skipTest('Optional OpenCV unavailable')
        if not MODEL_PATH.is_file(): self.skipTest('Optional YOLOX model unavailable')
        detector = YoloObjects(cv2)
        self.assertEqual(detector.detect(np.zeros((240,320,3),dtype=np.uint8)), [])


class PreparationGuiTests(unittest.TestCase):
    def setUp(self):
        try: self.root = tk.Tk()
        except tk.TclError as error: self.skipTest(str(error))
        self.root.withdraw()
        self.app = RehabMVP(self.root)
        self.addCleanup(self.app.close)

    def receive(self):
        report = sample_report();report['side']='right'
        self.app.receive_precheck(report)

    def test_live_evidence_updates_without_adopt_and_does_not_start_training(self):
        self.receive()
        self.root.after_cancel(self.app.precheck_poll_id)
        self.app.poll_precheck()
        self.assertEqual(self.app.auto_status[0].get(),'影像相符')
        self.assertTrue(all(v.get()=='未核對' for v in self.app.checks))
        self.assertFalse(self.app.prepared())
        self.app.contact_confirmed.set(True)
        self.assertTrue(self.app.prepared())
        self.assertFalse(self.app.running)
        self.assertFalse(self.app.viewer.records)

    def test_expiry_and_side_changes_invalidate_readiness(self):
        self.receive();self.app.contact_confirmed.set(True)
        self.app.readiness.received_at = time.monotonic()-3
        self.assertFalse(self.app.prepared())
        self.app.side.set('本人左側');self.app.change_side()
        self.assertIsNone(self.app.readiness.report)
        self.assertFalse(self.app.contact_confirmed.get())

    def test_precheck_connects_in_background_before_manual_gate(self):
        with mock.patch('rehab_records.mvp.threading.Thread') as thread:
            self.app.start_precheck()
        self.assertTrue(self.app.precheck_opening)
        thread.return_value.start.assert_called_once()
        self.assertIsNone(self.app.viewer.live_dialog)
        self.assertFalse(self.app.viewer.records)

    def test_precheck_controls_fit_default_window(self):
        self.root.deiconify(); self.receive();self.root.update()
        widget = self.app.contact_button
        self.assertTrue(widget.winfo_ismapped())
        self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),self.root.winfo_rooty()+self.root.winfo_height())
        self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),widget.master.winfo_rooty()+widget.master.winfo_height())


if __name__=='__main__':unittest.main()
