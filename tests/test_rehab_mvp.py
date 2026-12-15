"""Verify unified three-exercise start flow and metadata handoff in the MVP."""

from pathlib import Path
from datetime import datetime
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
                            self.assertEqual([s["actual_complete_total"] for s in record["summaries"]], [expected] * len(sides))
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

    def verify_preparation(self):
        for check in self.app.prep_check_vars.values():
            check.set(True)
        self.app._update_start_state()
        self.assertFalse(self.app.live_button.instate(["disabled"]))
        self.assertFalse(self.app.video_button.instate(["disabled"]))

    def test_unified_three_exercise_switches_and_side_controls(self):
        self.assertFalse(hasattr(self.app, "precheck_button"))
        self.assertFalse(hasattr(self.app, "demo_button"))
        self.assertFalse(hasattr(self.app.viewer, "video_button"))
        self.assertFalse(hasattr(self.app.viewer, "live_button"))

        self.app.exercise.set(EXERCISE_NAMES["trunk_side_bend"])
        self.app.change_exercise()
        self.assertEqual(self.app.side.get(), "本人左右側")
        self.assertTrue(self.app.side_box.instate(["disabled"]))
        self.assertEqual(self.app.live_button.cget("text"), "Camo 即時軀幹側彎…")
        self.assertEqual(self.app.video_button.cget("text"), "使用軀幹側彎影片…")

        self.app.exercise.set(EXERCISE_NAMES["knee_extension"])
        self.app.change_exercise()
        self.assertEqual(self.app.side.get(), "本人右側")
        self.assertFalse(self.app.side_box.instate(["disabled"]))
        self.assertEqual(self.app.live_button.cget("text"), "Camo 即時伸膝…")
        self.assertEqual(self.app.video_button.cget("text"), "使用伸膝影片…")

    def test_preparation_checks_gate_start_and_reset_on_exercise_or_side_change(self):
        self.assertTrue(all(not check.get() for check in self.app.prep_check_vars.values()))
        self.assertTrue(self.app.live_button.instate(["disabled"]))
        self.assertTrue(self.app.video_button.instate(["disabled"]))

        self.app.prep_check_vars["seat"].set(True)
        self.app.prep_check_vars["feet"].set(True)
        self.app._update_start_state()
        self.assertTrue(self.app.live_button.instate(["disabled"]))
        self.assertTrue(self.app.video_button.instate(["disabled"]))

        self.app.prep_check_vars["view"].set(True)
        self.app._update_start_state()
        self.assertFalse(self.app.live_button.instate(["disabled"]))
        self.assertFalse(self.app.video_button.instate(["disabled"]))

        self.app.side.set("本人左側")
        self.app.change_side()
        self.assertTrue(all(not check.get() for check in self.app.prep_check_vars.values()))
        self.assertTrue(self.app.live_button.instate(["disabled"]))
        self.assertTrue(self.app.video_button.instate(["disabled"]))

        self.verify_preparation()
        self.app.exercise.set(EXERCISE_NAMES["trunk_side_bend"])
        self.app.change_exercise()
        self.assertTrue(all(not check.get() for check in self.app.prep_check_vars.values()))
        self.assertTrue(self.app.live_button.instate(["disabled"]))
        self.assertTrue(self.app.video_button.instate(["disabled"]))

    def test_knee_and_elbow_carry_selected_side_into_video_and_live_dialogs(self):
        self.app.subject.set("subject-unified")
        self.app.session_date.set("2026-12-12")
        self.app.session_time.set("10:00")
        # The minute picker represents local wall time on each machine.
        # CI runs in UTC while developers may run in Asia/Taipei.
        expected_stamp = datetime(2026, 12, 12, 10, 0).astimezone().isoformat(timespec="seconds")
        for exercise_key in ("knee_extension", "elbow_flexion_extension"):
            with self.subTest(exercise=exercise_key):
                self.app.exercise.set(EXERCISE_NAMES[exercise_key])
                self.app.change_exercise()
                self.app.side.set("本人左側")
                self.verify_preparation()

                self.app.start_video()
                vd = self.app.viewer.video_dialog
                self.assertEqual(vd.exercise, exercise_key)
                self.assertEqual(vd.values["subject"].get(), "subject-unified")
                self.assertEqual(vd.values["side"].get(), "本人左側")
                self.assertEqual(vd.values["started_at"].get(), expected_stamp)
                self.assertFalse(vd.confirmed.get())
                self.assertFalse(vd.advanced_visible)
                vd.close()

                self.app.start_live()
                ld = self.app.viewer.live_dialog
                self.assertEqual(ld.exercise, exercise_key)
                self.assertEqual(ld.values["subject"].get(), "subject-unified")
                self.assertEqual(ld.values["side"].get(), "本人左側")
                self.assertEqual(ld.started_at, expected_stamp)
                self.assertFalse(ld.confirmed.get())
                self.assertFalse(ld.advanced_visible)
                ld.close()

    def test_trunk_opens_video_and_live_without_side_field(self):
        self.app.subject.set("subject-trunk")
        self.app.session_date.set("2026-12-12")
        self.app.session_time.set("10:00")
        self.app.exercise.set(EXERCISE_NAMES["trunk_side_bend"])
        self.app.change_exercise()
        self.verify_preparation()

        self.app.video_button.invoke()
        vd = self.app.viewer.video_dialog
        self.assertEqual(vd.exercise, "trunk_side_bend")
        self.assertEqual(vd.values["subject"].get(), "subject-trunk")
        self.assertFalse(vd.confirmed.get())
        vd.close()

        self.app.live_button.invoke()
        ld = self.app.viewer.live_dialog
        self.assertEqual(ld.exercise, "trunk_side_bend")
        self.assertEqual(ld.values["subject"].get(), "subject-trunk")
        self.assertFalse(ld.confirmed.get())
        ld.close()

    def test_empty_subject_or_bad_time_cannot_start(self):
        self.app.subject.set(" ")
        self.app.start_live()
        self.assertIsNone(self.app.viewer.live_dialog)
        self.assertIn("無法開始", self.app.message.get())

        self.app.subject.set("synthetic-test")
        self.app.session_date.set("2026-13-40")
        self.app.start_video()
        self.assertIsNone(self.app.viewer.video_dialog)
        self.assertIn("無法開始", self.app.message.get())

    def test_parallel_video_and_live_dialogs_are_blocked(self):
        self.app.subject.set("synthetic-live-test")
        self.verify_preparation()
        self.app.start_live()
        self.assertIsNotNone(self.app.viewer.live_dialog)
        self.app.start_video()
        self.assertIsNone(self.app.viewer.video_dialog)
        self.assertIn("先關閉即時鏡頭", self.app.message.get())

    def test_preparation_and_history_footer_fit_default_window(self):
        self.root.deiconify()
        self.root.update()
        for page, widget in ((self.app.preparation, self.app.live_button),
                             (self.app.history, self.app.viewer.feedback_label)):
            self.app.notebook.select(page)
            self.root.update()
            self.assertTrue(widget.winfo_ismapped())
            self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                 self.root.winfo_rooty() + self.root.winfo_height())
        self.assertGreater(self.app.viewer.detail.winfo_height(), 30)


if __name__ == "__main__":
    unittest.main()
