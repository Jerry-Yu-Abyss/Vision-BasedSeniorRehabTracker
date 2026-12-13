"""Review synchronization is tested with generated video and independent timestamps."""

from copy import deepcopy
import json
from pathlib import Path
import queue
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records import load_records
from rehab_records.gui import EXAMPLES
from rehab_records.review import ReviewDecoder, ReviewWindow, counts_at_time, frame_at_time, load_evidence, validate_analysis
from rehab_records.video import VideoAnalysis, file_sha256, save_evidence


def make_analysis():
    record=load_records(EXAMPLES/'t2.json')[0]
    trace=[dict(time_ms=t,angle_deg=a,phase='合成測試')
           for t,a in [(0,90),(2000,160),(4000,120),(6000,None),(8000,90),(10000,90)]]
    return VideoAnalysis(record,dict(video_sha256='a'*64,decoded_frames=len(trace),video_filename='synthetic.avi'),trace)


class ReviewDataTests(unittest.TestCase):
    def test_events_settle_only_at_end_and_missing_angles_remain_unknown(self):
        analysis=make_analysis()
        self.assertEqual(counts_at_time(analysis.record,2999)['complete'],0)
        self.assertEqual(counts_at_time(analysis.record,3000)['complete'],1)
        self.assertEqual(counts_at_time(analysis.record,10000),dict(complete=1,partial=1,gap=1))
        self.assertEqual(frame_at_time(analysis.trace,4001),3)
        self.assertEqual(frame_at_time(analysis.trace,999999),5)
        self.assertIsNone(analysis.trace[3]['angle_deg'])

    def test_evidence_roundtrip_excludes_private_path_and_rejects_bad_trace(self):
        analysis=make_analysis()
        analysis.video_path='private/path/not/exported.avi'
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'evidence.json'
            save_evidence(analysis,path)
            restored=load_evidence(path)
            self.assertEqual(restored.trace,analysis.trace)
            self.assertIsNone(restored.video_path)
            self.assertNotIn('private/path',path.read_text(encoding='utf-8'))
            for mutate in (lambda x:x.trace[1].update(time_ms=0),
                           lambda x:x.trace[1].update(angle_deg=200),
                           lambda x:x.metadata.update(decoded_frames=1),
                           lambda x:x.metadata.update(video_sha256='bad')):
                invalid=deepcopy(analysis)
                mutate(invalid)
                with self.assertRaises(ValueError):validate_analysis(invalid)

    def test_record_file_is_not_treated_as_evidence(self):
        with self.assertRaisesRegex(ValueError,'分析證據'):
            load_evidence(EXAMPLES/'t2.json')

    def test_elbow_review_frame_labels_missing_angle_and_reason(self):
        analysis = make_analysis()
        analysis.record["exercise"] = "elbow_flexion_extension"
        analysis.trace[3]["reason"] = "keypoints_missing"
        view = mock.Mock(analysis=analysis, playing=False)
        with mock.patch("rehab_records.review.tk.PhotoImage"):
            ReviewWindow.render(view, 3, b"preview")
        self.assertIn("肘角 未知（關鍵點缺漏）", view.position.set.call_args.args[0])

    def test_trunk_review_accepts_signed_angles_and_tracks_each_side(self):
        record = load_records(EXAMPLES / "t7-side-specific.json")[0]
        trace = [dict(time_ms=time_ms, angle_deg=angle, phase="合成測試")
                 for time_ms, angle in [(0, 0), (3000, None), (8000, -25), (10000, 0)]]
        analysis = VideoAnalysis(record, dict(video_sha256="a"*64, decoded_frames=len(trace)), trace)
        validate_analysis(analysis)
        view = mock.Mock(analysis=analysis, playing=False)
        view.kind_name.side_effect = ReviewWindow.kind_name
        with mock.patch("rehab_records.review.tk.PhotoImage"):
            ReviewWindow.render(view, 2, b"preview")
        message = view.position.set.call_args.args[0]
        self.assertIn("側彎角 本人右側 25.0°", message)
        self.assertIn("目前區段：本人右側 完整", message)
        self.assertIn("本人左側 完整 0、部分 0、缺漏 1", message)
        self.assertEqual(counts_at_time(record, 10000, side="right")["complete"], 1)
        self.assertEqual(counts_at_time(record, 10000, side="left")["complete"], 0)


class ReviewVideoTests(unittest.TestCase):
    def setUp(self):
        try:
            import cv2,numpy as np
        except ImportError:self.skipTest('Optional video packages not installed')
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'synthetic.avi'
        writer=cv2.VideoWriter(str(self.path),cv2.VideoWriter_fourcc(*'MJPG'),10,(160,120))
        self.assertTrue(writer.isOpened())
        for n in range(6):writer.write(np.full((120,160,3),n*30,dtype=np.uint8))
        writer.release()
        self.analysis=make_analysis()
        self.analysis.metadata.update(video_sha256=file_sha256(self.path))
        self.analysis.video_path=str(self.path)

    def test_decoder_seeks_requested_frame_and_rejects_wrong_video(self):
        decoder=ReviewDecoder(self.analysis,self.path)
        try:
            self.assertEqual(decoder.results.get(timeout=5)[0],'ready')
            decoder.request(7,4)
            kind,(sequence,index,png)=decoder.results.get(timeout=5)
            self.assertEqual((kind,sequence,index),('frame',7,4))
            self.assertTrue(png.startswith(b'\x89PNG'))
        finally:
            decoder.stop.set();decoder.thread.join(timeout=3)
        wrong=deepcopy(self.analysis)
        wrong.metadata['video_sha256']='b'*64
        decoder=ReviewDecoder(wrong,self.path)
        try:
            kind,error=decoder.results.get(timeout=5)
            self.assertEqual(kind,'error')
            self.assertIn('SHA-256',error)
        finally:
            decoder.stop.set();decoder.thread.join(timeout=3)

    def test_viewer_step_seek_play_and_report_reopen(self):
        try:root=tk.Tk()
        except tk.TclError as error:self.skipTest(str(error))
        root.withdraw()
        self.addCleanup(root.destroy)
        report=Path(self.folder.name)/'evidence.json'
        save_evidence(self.analysis,report)
        view=ReviewWindow(root,video_path=str(self.path),report_path=report)
        def close_view():
            view.close()
            if view.decoder is not None:view.decoder.thread.join(timeout=3)
        self.addCleanup(close_view)
        def wait_for(condition):
            deadline=time.monotonic()+5
            while not condition() and time.monotonic()<deadline:
                root.update();time.sleep(.01)
            self.assertTrue(condition())
        wait_for(lambda:view.ready and view.photo is not None)
        view.step(1)
        wait_for(lambda:view.index==1)
        self.assertIn('2.000',view.clock.get())
        view.request(3)
        wait_for(lambda:view.index==3)
        self.assertIn('膝角 未知',view.position.get())
        view.events.selection_set('0')
        view.seek_event()
        wait_for(lambda:view.index==0)
        view.speed.set('2')
        view.toggle()
        wait_for(lambda:view.index>=1)
        view.pause()
        self.assertFalse(view.playing)

    def test_decoder_draws_pose_overlay_and_respects_toggle(self):
        analysis = deepcopy(self.analysis)
        analysis.trace[0]["points"] = [[0.25, 0.3], [0.5, 0.5], [0.75, 0.5]]
        validate_analysis(analysis)
        decoder = ReviewDecoder(analysis, self.path)
        try:
            self.assertEqual(decoder.results.get(timeout=5)[0], "ready")
            decoder.request(1, 0, show_overlay=True)
            _, (_, _, png_on) = decoder.results.get(timeout=5)
            decoder.request(2, 0, show_overlay=False)
            _, (_, _, png_off) = decoder.results.get(timeout=5)
            self.assertNotEqual(png_on, png_off)
        finally:
            decoder.stop.set()
            decoder.thread.join(timeout=3)

        bad = deepcopy(analysis)
        bad.trace[0]["points"] = [[1.5, 0.2]]
        with self.assertRaisesRegex(ValueError, "points"):
            validate_analysis(bad)


if __name__=='__main__':unittest.main()
