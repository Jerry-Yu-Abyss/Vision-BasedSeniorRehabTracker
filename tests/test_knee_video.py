"""Independent motion sequences and video-boundary failure tests."""

from datetime import datetime
import json
import math
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest

from rehab_records import validate_record
from rehab_records.knee import KneeCounter, KneeSettings, knee_angle
from rehab_records.video import AnalysisCancelled, VideoAnalysis, analyse_video, file_sha256, save_evidence


class KneeCounterTests(unittest.TestCase):
    def run_sequence(self, angles):
        counter=KneeCounter('right',KneeSettings(settle_ms=0))
        for i,angle in enumerate(angles):
            counter.step(i*200,angle)
        return counter,counter.finish(len(angles)*200)

    def test_t1_target_hold_counts_once_then_second_cycle(self):
        counter,summary=self.run_sequence([90,120,160,160,160,90,90,120,160,90])
        self.assertEqual((summary['confirmed_complete'],summary['partial'],summary['gap_segments']),(2,0,0))
        self.assertEqual(summary['actual_complete_total'],2)

    def test_t2_partial_and_occlusion_are_separate_and_total_unknown(self):
        counter,summary=self.run_sequence([90,120,160,90,120,135,90,120,None,None,90])
        self.assertEqual((summary['confirmed_complete'],summary['partial'],summary['gap_segments']),(1,1,1))
        self.assertIsNone(summary['actual_complete_total'])
        self.assertEqual([e['kind'] for e in counter.events],['complete','partial','gap'])

    def test_occluded_attempt_not_partial_and_recovery_requires_start(self):
        counter,summary=self.run_sequence([90,120,None,160,160,90,120,160,90])
        self.assertEqual((summary['confirmed_complete'],summary['partial'],summary['gap_segments']),(1,0,1))

    def test_initial_midcycle_and_end_midcycle_are_gaps(self):
        counter,summary=self.run_sequence([160,90,120,160])
        self.assertEqual(summary['confirmed_complete'],0)
        self.assertEqual(summary['gap_segments'],2)

    def test_prepare_jitter_does_not_start_attempt(self):
        _,summary=self.run_sequence([90,99,105,110,90])
        self.assertEqual((summary['confirmed_complete'],summary['partial'],summary['gap_segments']),(0,0,0))

    def test_short_target_spike_is_not_confirmed(self):
        c=KneeCounter('right')
        for t,a in [(0,90),(150,90),(300,120),(450,120),(500,160),(530,120),(700,90),(850,90)]:
            c.step(t,a)
        self.assertEqual(c.finish(1000)['partial'],1)

    def test_brief_activation_spike_after_prepare_does_not_count_partial(self):
        c=KneeCounter('right')
        for t,a in [(0,90),(200,90),(400,105),(600,105),(800,116),
                    (830,105),(1000,90),(1200,90)]:
            c.step(t,a)
        summary=c.finish(1400)
        self.assertEqual((summary['confirmed_complete'],summary['partial'],summary['gap_segments']),(0,0,0))

    def test_separate_short_threshold_crossings_do_not_accumulate(self):
        c=KneeCounter('right')
        for t,a in [(0,90),(200,90),(400,116),(450,110),(500,116),
                    (550,110),(600,116),(650,110),(800,90),(1000,90)]:
            c.step(t,a)
        self.assertEqual(c.finish(1200)['partial'],0)

    def test_sustained_activation_starts_at_threshold_crossing(self):
        c=KneeCounter('right')
        for t,a in [(0,90),(200,90),(400,105),(600,120),(750,120),
                    (900,90),(1100,90)]:
            c.step(t,a)
        self.assertEqual(c.finish(1300)['partial'],1)
        self.assertEqual(c.events[0]['start_ms'],600)

    def test_activation_continues_across_moving_to_target_band(self):
        c=KneeCounter('right')
        for t,a in [(0,90),(200,90),(400,120),(460,160),(530,160),
                    (600,160),(800,90),(1000,90)]:
            c.step(t,a)
        self.assertEqual(c.finish(1200)['confirmed_complete'],1)

    def test_invalid_settings_time_and_angles_are_rejected(self):
        for settings in [KneeSettings(start_angle=160),KneeSettings(visibility=2),KneeSettings(target_angle=math.nan)]:
            with self.assertRaises(ValueError):settings.validate()
        c=KneeCounter('right')
        c.step(10,90)
        with self.assertRaises(ValueError):c.step(9,90)
        with self.assertRaises(ValueError):c.step(11,math.nan)

    def test_pixel_geometry_and_missing_visibility(self):
        points=[SimpleNamespace(x=.5,y=.5,visibility=1,presence=1) for _ in range(33)]
        points[24]=SimpleNamespace(x=.5,y=.25,visibility=1,presence=1)
        points[28]=SimpleNamespace(x=.75,y=.5,visibility=1,presence=1)
        self.assertAlmostEqual(knee_angle(points,640,480,'right',.65),90)
        points[28].visibility=.1
        self.assertIsNone(knee_angle(points,640,480,'right',.65))


class VideoBoundaryTests(unittest.TestCase):
    def test_missing_input_does_not_open_camera(self):
        with self.assertRaisesRegex(ValueError,'本機影片'):
            analyse_video('0',side='right',subject_id='test')

    def test_blank_video_real_model_produces_no_detection(self):
        try:
            import cv2
            import numpy as np
            import mediapipe
        except ImportError:
            self.skipTest('Optional video packages not installed')
        from rehab_records.video import MODEL_PATH
        if not MODEL_PATH.is_file():self.skipTest('Full model not downloaded')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'blank.avi'
            writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'MJPG'),10,(160,120))
            self.assertTrue(writer.isOpened())
            for _ in range(8):writer.write(np.zeros((120,160,3),dtype=np.uint8))
            writer.release()
            updates=[]
            result=analyse_video(path,side='right',subject_id='synthetic-blank',progress=updates.append)
            validate_record(result.record)
            self.assertEqual(result.record['status'],'no_detection')
            self.assertIsNone(result.record['summaries'])
            self.assertEqual(result.metadata['decoded_frames'],8)
            self.assertEqual(result.metadata['counter_version'],'knee-rule-0.2')
            self.assertTrue(updates)
            self.assertTrue(all(t['angle_deg'] is None for t in result.trace))
            evidence=Path(folder)/'evidence.json'
            save_evidence(result,evidence)
            self.assertEqual(json.loads(evidence.read_text(encoding='utf-8'))['metadata']['decoded_frames'],8)
            cancellation=threading.Event();cancellation.set()
            with self.assertRaises(AnalysisCancelled):
                analyse_video(path,side='right',subject_id='test',cancel=cancellation)

    def test_bad_video_fails_instead_of_normal_zero(self):
        try:import cv2,mediapipe
        except ImportError:self.skipTest('Optional video packages not installed')
        from rehab_records.video import MODEL_PATH
        if not MODEL_PATH.is_file():self.skipTest('Full model not downloaded')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'bad.mp4';path.write_bytes(b'not video')
            with self.assertRaisesRegex(ValueError,'解碼'):
                analyse_video(path,side='right',subject_id='test')


if __name__=='__main__':unittest.main()
