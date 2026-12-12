"""Verify preparation gates and synthetic/real input boundaries in the MVP."""

from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from rehab_records import export_records, load_records
from rehab_records.gui import EXERCISE_NAMES
from rehab_records.mvp import RehabMVP, demo_record


STAMP = "2026-12-12T10:00:00+08:00"


class DemoRecordTests(unittest.TestCase):
    def test_three_exercises_and_sides_roundtrip_with_expected_summaries(self):
        for exercise in EXERCISE_NAMES:
            for sides in (["left"], ["right"], ["left", "right"]):
                if exercise != "trunk_side_bend" and len(sides) == 2:
                    continue
                for limited in (True, False):
                    with self.subTest(exercise=exercise, sides=sides, limited=limited):
                        record = demo_record(exercise, sides, "synthetic-test", STAMP, limited)
                        self.assertEqual(record["source"]["kind"], "synthetic")
                        self.assertEqual(record["sides"], sides)
                        if limited:
                            self.assertIsNone(record["summaries"][0]["actual_complete_total"])
                            self.assertEqual(record["summaries"][0]["gap_segments"], 1)
                        else:
                            expected = 2 if exercise == "knee_extension" else 1
                            self.assertEqual([s["actual_complete_total"] for s in record["summaries"]], [expected]*len(sides))
                        with tempfile.TemporaryDirectory() as folder:
                            path = Path(folder) / "records.json"
                            export_records([record], path)
                            self.assertEqual(load_records(path), [record])

    def test_t2_t5_and_t7_answers(self):
        knee = demo_record("knee_extension", ["right"], "synthetic-test", STAMP)["summaries"][0]
        self.assertEqual((knee["confirmed_complete"], knee["partial"], knee["gap_segments"]), (1, 1, 1))
        elbow = demo_record("elbow_flexion_extension", ["right"], "synthetic-test", STAMP)["summaries"][0]
        self.assertEqual((elbow["confirmed_complete"], elbow["partial"], elbow["gap_segments"]), (1, 0, 1))
        left, right = demo_record("trunk_side_bend", ["left", "right"], "synthetic-test", STAMP)["summaries"]
        self.assertEqual((left["confirmed_complete"], left["actual_complete_total"]), (0, None))
        self.assertEqual((right["confirmed_complete"], right["actual_complete_total"]), (1, 1))

    def test_invalid_identity_time_side_and_exercise_are_rejected(self):
        for exercise, sides, subject, stamp in (("other", ["right"], "test", STAMP),
                                                ("knee_extension", ["left", "right"], "test", STAMP),
                                                ("knee_extension", ["unknown"], "test", STAMP),
                                                ("knee_extension", [], "test", STAMP),
                                                ("knee_extension", ["right"], " ", STAMP),
                                                ("knee_extension", ["right"], "test", "2026-12-12")):
            with self.subTest(exercise=exercise, sides=sides, subject=subject, stamp=stamp):
                with self.assertRaises(ValueError):
                    demo_record(exercise, sides, subject, stamp)


class MVPFlowTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.app = RehabMVP(self.root)
        self.addCleanup(self.app.close)

    def prepare(self):
        self.app.check_mode.set('manual')
        self.app.set_check_mode()
        for variable in self.app.checks:
            variable.set("已核對")

    def finish(self):
        self.root.after_cancel(self.app.timer)
        self.app.timer = None
        self.app.advance_demo(4)
        self.root.update()

    def test_preparation_gate_blocks_unconfirmed_adjust_and_unreadable(self):
        self.assertEqual(len(self.app.checks), 1)
        for value in ("未核對", "需調整", "無法確認"):
            self.prepare()
            self.app.checks[0].set(value)
            self.app.start_demo()
            self.assertFalse(self.app.running)
            self.assertFalse(self.app.viewer.records)
            self.assertIn("尚未完成準備", self.app.message.get())

    def test_demo_appends_unknown_summary_and_cancellation_preserves_records(self):
        self.prepare()
        self.app.start_demo()
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.notebook.tab(self.app.history, "state"), "disabled")
        self.finish()
        self.assertEqual(self.app.viewer.metrics["actual_complete_total"].get(), "未知")
        self.assertIn("合成", self.app.viewer.source.get())
        self.assertEqual(self.app.notebook.select(), str(self.app.history))
        before = list(self.app.viewer.records)
        self.app.start_demo()
        self.app.cancel_demo()
        self.root.update()
        self.assertEqual(self.app.viewer.records, before)
        self.assertIsNone(self.app.timer)
        self.assertFalse(self.app.running)
        self.assertIn("未加入中途結果", self.app.message.get())

    def test_switch_resets_checks_and_bilateral_result_retains_right_total(self):
        self.prepare()
        self.app.exercise.set(EXERCISE_NAMES["trunk_side_bend"])
        self.app.change_exercise()
        self.assertEqual(self.app.side.get(), "本人左右側")
        self.assertTrue(all(v.get() == "未核對" for v in self.app.checks))
        self.assertFalse(self.app.video_button.instate(["disabled"]))
        self.assertFalse(self.app.live_button.instate(["disabled"]))
        self.app.video_button.invoke()
        dialog = self.app.viewer.video_dialog
        self.assertEqual(dialog.exercise, "trunk_side_bend")
        self.assertFalse(dialog.confirmed.get())
        dialog.close()
        self.app.live_button.invoke()
        live_dialog = self.app.viewer.live_dialog
        self.assertEqual(live_dialog.exercise, "trunk_side_bend")
        self.assertFalse(live_dialog.confirmed.get())
        live_dialog.close()
        self.prepare()
        self.app.start_demo()
        self.finish()
        self.app.viewer.filters["side"].set("本人右側")
        self.app.viewer.apply_filters()
        self.assertEqual(self.app.viewer.metrics["actual_complete_total"].get(), "1")

    def test_real_video_receives_metadata_but_requires_framing_confirmation(self):
        self.prepare()
        self.app.subject.set("synthetic-video-test")
        self.app.side.set("本人左側")
        self.app.stamp.set(STAMP)
        self.app.start_video()
        dialog = self.app.viewer.video_dialog
        self.assertEqual(dialog.values["subject"].get(), "synthetic-video-test")
        self.assertEqual(dialog.values["side"].get(), "本人左側")
        self.assertEqual(dialog.values["started_at"].get(), STAMP)
        self.assertFalse(dialog.confirmed.get())
        self.assertFalse(dialog.running)
        self.app.start_demo()
        self.assertFalse(self.app.running)
        self.assertIn("關閉目前的影片分析", self.app.message.get())

    def test_elbow_video_opens_without_live_preparation_and_has_no_default_side(self):
        self.app.subject.set("synthetic-elbow-test")
        self.app.stamp.set(STAMP)
        self.app.side.set("本人右側")
        self.app.exercise.set(EXERCISE_NAMES["elbow_flexion_extension"])
        self.app.change_exercise()
        self.assertFalse(self.app.video_button.instate(["disabled"]))
        self.assertFalse(self.app.live_button.instate(["disabled"]))
        self.assertTrue(all(variable.get() == "未核對" for variable in self.app.checks))

        self.app.video_button.invoke()
        dialog = self.app.viewer.video_dialog
        self.assertEqual(dialog.exercise, "elbow_flexion_extension")
        self.assertEqual(dialog.values["subject"].get(), "synthetic-elbow-test")
        self.assertEqual(dialog.values["started_at"].get(), STAMP)
        self.assertEqual(dialog.values["side"].get(), "")
        self.assertFalse(dialog.confirmed.get())
        dialog.close()

        self.app.live_button.invoke()
        live_dialog = self.app.viewer.live_dialog
        self.assertEqual(live_dialog.exercise, "elbow_flexion_extension")
        self.assertEqual(live_dialog.values["subject"].get(), "synthetic-elbow-test")
        self.assertEqual(live_dialog.values["side"].get(), "")
        self.assertFalse(live_dialog.confirmed.get())

    def test_empty_subject_or_bad_time_cannot_start(self):
        self.prepare()
        self.app.subject.set(" ")
        self.app.start_demo()
        self.assertFalse(self.app.running)
        self.app.subject.set("synthetic-test")
        self.app.stamp.set("invalid")
        self.app.start_video()
        self.assertIsNone(self.app.viewer.video_dialog)
        self.assertIn("無法開始", self.app.message.get())

    def test_live_camera_receives_subject_side_and_blocks_parallel_demo(self):
        self.prepare()
        self.app.subject.set('synthetic-live-test')
        self.app.side.set('本人左側')
        self.app.start_live()
        dialog = self.app.viewer.live_dialog
        self.assertEqual(dialog.values['subject'].get(), 'synthetic-live-test')
        self.assertEqual(dialog.values['side'].get(), '本人左側')
        self.assertFalse(dialog.confirmed.get())
        self.app.start_demo()
        self.assertFalse(self.app.running)
        self.assertIn('關閉目前的即時鏡頭', self.app.message.get())

    def test_preparation_and_history_footer_fit_default_window(self):
        self.root.deiconify()
        self.root.update()
        for page, widget in ((self.app.preparation, self.app.demo_button),
                              (self.app.history, self.app.viewer.feedback_label)):
            self.app.notebook.select(page)
            self.root.update()
            self.assertTrue(widget.winfo_ismapped())
            self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),
                                 self.root.winfo_rooty()+self.root.winfo_height())
        self.assertGreater(self.app.viewer.detail.winfo_height(), 30)


if __name__ == "__main__":
    unittest.main()
