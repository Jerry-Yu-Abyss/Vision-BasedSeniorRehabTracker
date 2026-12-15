"""Exercise the viewer against the record contract, including failed imports."""

from pathlib import Path
import os
import queue
import subprocess
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records import load_records
from rehab_records.gui import EXAMPLES, EXERCISE_NAMES, RecordViewer
from rehab_records.mvp import demo_record
from rehab_records.video import VideoAnalysis
from rehab_records.video_view import VideoDialog


class VideoDialogPollTests(unittest.TestCase):
    def test_final_preview_cannot_replace_completed_summary(self):
        dialog = mock.Mock()
        dialog.running = True
        dialog.cancel_event.is_set.return_value = False
        dialog.inputs = ()
        dialog.previews = queue.Queue(maxsize=1)
        dialog.saved = queue.Queue()
        result = VideoAnalysis({"summaries": [
            {"confirmed_complete": 4, "partial": 0, "gap_segments": 2},
        ]}, {}, [])

        completed = queue.Queue()
        completed.put_nowait((result, None))

        def take_completed():
            outcome = completed.get_nowait()
            # The worker sends the last preview after poll has checked for it.
            dialog.previews.put_nowait(dict(png=b"preview", frame=9, total=10,
                                           angle=160.0, time_ms=300, phase="伸膝中"))
            return outcome

        dialog.completed.get_nowait.side_effect = take_completed
        with mock.patch("rehab_records.video_view.tk.PhotoImage"):
            VideoDialog.poll(dialog)
            self.assertIn("完整 4", dialog.message.set.call_args.args[0])
            VideoDialog.poll(dialog)
        self.assertIn("完整 4", dialog.message.set.call_args.args[0])
        dialog.progress.configure.assert_called_once_with(value=100)
        dialog.on_result.assert_called_once_with(result)


class RecordViewerTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.viewer = RecordViewer(self.root)
        self.addCleanup(self.viewer.close)

    def wait_task(self):
        deadline = time.monotonic() + 5
        while self.viewer.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.viewer.busy)
        self.root.update()

    def test_t8_filter_switch_and_unknown_summary(self):
        view = self.viewer
        view.set_records(load_records(EXAMPLES / "t8-records.json"), "t8.json")
        for key, value in (("subject", "synthetic-person-001"), ("date", "2026-12-10"),
                           ("exercise", EXERCISE_NAMES["knee_extension"]), ("side", "本人右側")):
            view.filters[key].set(value)
        view.apply_filters()
        self.assertEqual([r["record_id"] for r in view.visible], ["synthetic-t2"])
        self.assertEqual(view.metrics["actual_complete_total"].get(), "未知")
        self.assertIn("遮擋", view.detail.get("1.0", "end"))
        view.filters["exercise"].set(EXERCISE_NAMES["elbow_flexion_extension"])
        view.apply_filters()
        self.assertEqual([r["record_id"] for r in view.visible], ["synthetic-t4"])
        self.assertEqual(view.metrics["actual_complete_total"].get(), "1")
        self.assertEqual(view.metrics["gap_segments"].get(), "0")

    def test_default_window_keeps_feedback_and_details_visible(self):
        self.root.deiconify()
        self.root.update()
        label = self.viewer.feedback_label
        self.assertTrue(label.winfo_ismapped())
        self.assertLessEqual(label.winfo_rooty() + label.winfo_height(),
                             self.root.winfo_rooty() + self.root.winfo_height())
        self.assertGreater(self.viewer.detail.winfo_height(), 30)

    def test_compact_1024x768_screen_keeps_details_visible(self):
        compact = tk.Tk()
        try:
            with mock.patch.object(compact, "winfo_screenwidth", return_value=1024), \
                 mock.patch.object(compact, "winfo_screenheight", return_value=768):
                viewer = RecordViewer(compact)
            compact.update()
            self.assertGreater(viewer.detail.winfo_height(), 30)
            self.assertLessEqual(viewer.feedback_label.winfo_rooty() + viewer.feedback_label.winfo_height(),
                                 compact.winfo_rooty() + compact.winfo_height())
        finally:
            if compact.winfo_exists():
                viewer.close()

    def test_resizing_record_window_keeps_table_details_and_feedback_visible(self):
        self.viewer.set_records(load_records(EXAMPLES / "t8-records.json"), "test")
        self.root.deiconify()
        for geometry in ("900x620", "1120x740", "964x648"):
            with self.subTest(geometry=geometry):
                self.root.geometry(geometry)
                self.root.update()
                for widget in (self.viewer.table, self.viewer.detail, self.viewer.feedback_label):
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreater(widget.winfo_height(), 20)
                    self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                         self.root.winfo_rooty() + self.root.winfo_height())
                self.assertGreater(self.viewer.detail.winfo_height(), 30)

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_launcher_runs_from_another_directory(self):
        launcher = Path(__file__).resolve().parents[1] / "start_records.cmd"
        with tempfile.TemporaryDirectory(prefix="record launcher 空白 ") as folder:
            run = subprocess.run(["cmd", "/d", "/c", str(launcher), "--help"],
                                 cwd=folder, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(b"gui", run.stdout)

    def test_states_and_empty_query_clear_old_counts(self):
        view = self.viewer
        view.set_records(load_records(EXAMPLES / "states.json"), "states.json")
        self.assertEqual(view.metrics["actual_complete_total"].get(), "0")
        for index in (1, 2, 3):
            view.table.selection_set(str(index))
            view.show_selection()
            self.assertEqual(view.metrics["confirmed_complete"].get(), "—")
            self.assertIn("沒有有效小結", view.notice.get())
        view.filters["side"].set("本人左側")
        view.apply_filters()
        self.assertFalse(view.visible)
        self.assertEqual(view.metrics["actual_complete_total"].get(), "—")
        self.assertTrue(view.export_button.instate(["disabled"]))

    def test_side_bend_selects_independent_side_summary(self):
        view = self.viewer
        view.set_records(load_records(EXAMPLES / "t7-side-specific.json"), "t7.json")
        for side, expected in (("本人左側", "未知"), ("本人右側", "1")):
            view.filters["side"].set(side)
            view.apply_filters()
            self.assertEqual(view.metrics["actual_complete_total"].get(), expected)

    def test_background_load_failure_preserves_records_and_allows_retry(self):
        view = self.viewer
        view.load_path(EXAMPLES / "t2.json")
        self.wait_task()
        before = list(view.records)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text('{"invalid": true}', encoding="utf-8")
            view.load_path(path)
            self.wait_task()
        self.assertEqual(view.records, before)
        self.assertIn("操作失敗", view.feedback.get())
        view.load_path(EXAMPLES / "t8-records.json")
        self.wait_task()
        self.assertEqual(len(view.records), 4)

    def test_filtered_export_reopens_and_cancel_does_nothing(self):
        view = self.viewer
        view.set_records(load_records(EXAMPLES / "t8-records.json"), "t8.json")
        view.filters["exercise"].set(EXERCISE_NAMES["elbow_flexion_extension"])
        view.apply_filters()
        with mock.patch("rehab_records.gui.filedialog.asksaveasfilename", return_value=""):
            view.save_file()
        self.assertFalse(view.busy)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "export.json"
            with mock.patch("rehab_records.gui.filedialog.asksaveasfilename", return_value=str(path)):
                view.save_file()
            self.wait_task()
            self.assertEqual([r["record_id"] for r in load_records(path)], ["synthetic-t4"])

    def test_video_invalid_parameters_do_not_start(self):
        self.viewer.open_video()
        dialog=self.viewer.video_dialog
        self.assertFalse(dialog.advanced_visible)
        dialog.toggle_advanced()
        self.assertTrue(dialog.advanced_visible)
        dialog.start()
        self.assertFalse(dialog.running)
        self.assertIn("勾選",dialog.message.get())
        dialog.confirmed.set(True)
        dialog.values['target_angle'].set('invalid')
        dialog.start()
        self.assertFalse(dialog.running)
        self.assertIn("無法開始",dialog.message.get())

    def test_dev_bar_toggle_and_unsaved_model_record_guard(self):
        self.assertFalse(self.viewer.dev_visible)
        self.viewer.toggle_dev_bar()
        self.assertTrue(self.viewer.dev_visible)
        record = load_records(EXAMPLES / "t2.json")[0]
        record["record_id"] = "unsaved-model-guard"
        record["source"] = {"kind": "model", "reference": "mocked"}
        self.viewer.accept_video(VideoAnalysis(record, {"video_filename": "demo.mp4"}, []))
        self.assertTrue(self.viewer.has_unsaved_model_records)
        with mock.patch("rehab_records.gui.messagebox.askyesno", return_value=False) as ask:
            self.viewer.load_demo()
            ask.assert_called_once()
        self.assertFalse(self.viewer.busy)
        self.assertEqual([r["record_id"] for r in self.viewer.records], ["unsaved-model-guard"])

    def test_elbow_video_requires_side_and_passes_hold_to_analysis_and_review(self):
        exercise = "elbow_flexion_extension"
        dialog = self.viewer.open_video(exercise=exercise)
        self.assertIsNone(self.viewer.open_video())
        self.assertIs(self.viewer.video_dialog, dialog)
        self.assertIn("再切換動作", self.viewer.feedback.get())
        record = demo_record(exercise, ["left"], "synthetic-elbow-test", "2026-12-12T10:00:00+08:00", limited=False)
        record["source"] = {"kind": "model", "reference": "mocked inference"}
        result = VideoAnalysis(record, {"video_filename": "elbow.avi"}, [])
        with tempfile.TemporaryDirectory() as folder:
            for name in ("initial.avi", "elbow.avi"):
                (Path(folder) / name).write_bytes(b"test")
            dialog.path.set(str(Path(folder) / "initial.avi"))
            dialog.values["side"].set("本人右側")
            dialog.confirmed.set(True)
            path = str(Path(folder) / "elbow.avi")
            dialog.path.set(path)
            self.assertEqual(dialog.values["side"].get(), "")
            self.assertFalse(dialog.confirmed.get())
            with mock.patch("rehab_records.video_view.analyse_video", return_value=result) as analyse:
                dialog.confirmed.set(True)
                dialog.start()
                analyse.assert_not_called()
                self.assertIn("本人左側或右側", dialog.message.get())
                dialog.values["side"].set("本人左側")
                self.assertFalse(dialog.confirmed.get())
                dialog.confirmed.set(True)
                dialog.values["hold_ms"].set("200")
                dialog.start()
                self.wait_video(dialog)
            analyse.assert_called_once()
            self.assertEqual(analyse.call_args.args, (path,))
            self.assertEqual(analyse.call_args.kwargs["exercise"], exercise)
            self.assertEqual(analyse.call_args.kwargs["side"], "left")
            self.assertEqual(analyse.call_args.kwargs["settings"].hold_ms, 200)
        self.assertEqual(self.viewer.records, [record])
        self.assertTrue(dialog.review_button.instate(["!disabled"]))
        with mock.patch("rehab_records.review.ReviewWindow") as review:
            review.return_value.winfo_exists.return_value = False
            dialog.review_button.invoke()
            review.assert_called_once_with(dialog, result)

    def test_trunk_video_confirms_framing_and_passes_bilateral_settings(self):
        exercise = "trunk_side_bend"
        dialog = self.viewer.open_video(exercise=exercise)
        record = load_records(EXAMPLES / "t7-side-specific.json")[0]
        record["source"] = {"kind": "model", "reference": "mocked inference"}
        result = VideoAnalysis(record, {"video_filename": "trunk.avi"}, [])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trunk.avi"
            path.write_bytes(b"test")
            dialog.confirmed.set(True)
            dialog.mirrored.set(True)
            self.assertFalse(dialog.confirmed.get())
            dialog.path.set(str(path))
            self.assertFalse(dialog.mirrored.get())
            with mock.patch("rehab_records.video_view.analyse_video", return_value=result) as analyse:
                dialog.start()
                analyse.assert_not_called()
                self.assertIn("正面取景", dialog.message.get())
                dialog.mirrored.set(True)
                dialog.confirmed.set(True)
                dialog.values["left_target_angle"].set("25")
                dialog.values["right_target_angle"].set("20")
                dialog.values["hold_ms"].set("250")
                dialog.start()
                self.wait_video(dialog)
            analyse.assert_called_once()
            self.assertEqual(analyse.call_args.kwargs["exercise"], exercise)
            self.assertEqual(analyse.call_args.kwargs["side"], "both")
            settings = analyse.call_args.kwargs["settings"]
            self.assertEqual((settings.left_target_angle, settings.right_target_angle, settings.hold_ms), (25, 20, 250))
            self.assertTrue(settings.mirrored)
        self.assertEqual(self.viewer.records, [record])
        self.assertIn("本人左側 完整 0、部分 0、缺漏 1", dialog.message.get())
        self.assertIn("本人右側 完整 1、部分 0、缺漏 0", dialog.message.get())
        self.assertTrue(dialog.review_button.instate(["!disabled"]))

    def test_video_failure_then_retry_preserves_and_appends_record(self):
        from rehab_records.video import VideoAnalysis
        self.viewer.set_records(load_records(EXAMPLES/'t8-records.json'),'t8.json')
        self.viewer.open_video()
        dialog=self.viewer.video_dialog
        dialog.confirmed.set(True)
        record=load_records(EXAMPLES/'t2.json')[0]
        record['record_id']='model-video-test'
        record['source']={'kind':'model','reference':'mocked inference; GUI test only'}
        result=VideoAnalysis(record,{'video_filename':'test.avi'},[])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test.avi';path.write_bytes(b'test')
            dialog.path.set(str(path))
            with mock.patch('rehab_records.video_view.analyse_video',side_effect=RuntimeError('decode failure')):
                dialog.start()
                self.wait_video(dialog)
            self.assertEqual(len(self.viewer.records),4)
            self.assertIn('分析失敗',dialog.message.get())
            with mock.patch('rehab_records.video_view.analyse_video',return_value=result):
                dialog.start()
                self.wait_video(dialog)
            self.assertEqual(len(self.viewer.records),5)
            self.assertEqual(self.viewer.records[-1]['record_id'],'model-video-test')
            self.assertEqual(self.viewer.metrics['actual_complete_total'].get(),'未知')

    def test_video_cancel_preserves_existing_records(self):
        from rehab_records.video import AnalysisCancelled
        self.viewer.set_records(load_records(EXAMPLES/'t2.json'),'t2.json')
        self.viewer.open_video()
        dialog=self.viewer.video_dialog
        dialog.confirmed.set(True)
        def cancelled(*args,**kwargs):
            kwargs['cancel'].wait(3)
            raise AnalysisCancelled('已取消分析')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test.avi';path.write_bytes(b'test')
            dialog.path.set(str(path))
            with mock.patch('rehab_records.video_view.analyse_video',side_effect=cancelled):
                dialog.start()
                dialog.cancel()
                self.wait_video(dialog)
        self.assertEqual(len(self.viewer.records),1)
        self.assertIn('已取消',dialog.message.get())

    def wait_video(self,dialog):
        deadline=time.monotonic()+5
        while dialog.running and time.monotonic()<deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(dialog.running)

    def test_video_cancel_before_delivery_discards_finished_result(self):
        from rehab_records.video import VideoAnalysis
        self.viewer.open_video()
        dialog=self.viewer.video_dialog
        dialog.running=True
        record=load_records(EXAMPLES/'t2.json')[0]
        dialog.completed.put((VideoAnalysis(record,{'video_filename':'test.avi'},[]),None))
        dialog.cancel()
        self.wait_video(dialog)
        self.assertFalse(self.viewer.records)
        self.assertIn('已取消',dialog.message.get())


if __name__ == "__main__":
    unittest.main()
