"""Tests for Step 4 cross-day count & ROM trends, gap warnings, and auto-refresh."""

import gc
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest

from rehab_records import RecordStore, SCHEMA_VERSION, validate_record
from rehab_records.gui import EXERCISE_NAMES
from rehab_records.mvp import RehabMVP
from rehab_records.trend_view import adaptive_advice, build_trend_series, summarize_trend
from rehab_records.video import VideoAnalysis


def make_record(
    record_id,
    *,
    subject_id="patient-001",
    started_at,
    exercise="knee_extension",
    sides=None,
    complete=2,
    gap=0,
    min_angle=90.0,
    max_angle=160.0,
    rom=70.0,
):
    sides = sides or (["left", "right"] if exercise == "trunk_side_bend" else ["right"])
    events = []
    t = 0
    for _ in range(complete):
        events.append(dict(kind="complete", side=sides[0], start_ms=t, end_ms=t + 2000, reason=None))
        t += 2500
    for _ in range(gap):
        events.append(dict(kind="gap", side=sides[0], start_ms=t, end_ms=t + 2000, reason="occluded"))
        t += 2500
    summaries = []
    for side in sides:
        c = sum(e["kind"] == "complete" and e["side"] == side for e in events)
        g = sum(e["kind"] == "gap" and e["side"] == side for e in events)
        summaries.append(dict(
            side=side, confirmed_complete=c, partial=0, gap_segments=g,
            actual_complete_total=None if g else c,
            min_angle_deg=min_angle, max_angle_deg=max_angle, rom_deg=rom,
        ))
    record = dict(
        schema_version=SCHEMA_VERSION,
        record_id=record_id,
        session_id=f"sess-{record_id}",
        subject_id=subject_id,
        source=dict(kind="model", reference="trend-test"),
        started_at=started_at,
        exercise=exercise,
        sides=list(sides),
        status="limited" if gap else "ok",
        duration_ms=max(1000, t + 500),
        events=events,
        summaries=summaries,
        error=None,
    )
    validate_record(record)
    return record


class TrendDataTests(unittest.TestCase):
    def test_chronological_sort_same_day_labels_and_gap_warning(self):
        r2 = make_record("r-day2", started_at="2026-12-10T10:00:00+08:00", complete=1, gap=1,
                         min_angle=92.0, max_angle=168.0, rom=76.0)
        r1a = make_record("r-day1a", started_at="2026-12-08T09:00:00+08:00", complete=2, gap=0,
                          min_angle=95.0, max_angle=158.0, rom=63.0)
        r1b = make_record("r-day1b", started_at="2026-12-08T15:00:00+08:00", complete=3, gap=0,
                          min_angle=93.0, max_angle=163.0, rom=70.0)
        points = build_trend_series([r2, r1b, r1a], subject_id="patient-001",
                                    exercise="knee_extension", side="right")
        self.assertEqual([p["record_id"] for p in points], ["r-day1a", "r-day1b", "r-day2"])
        self.assertEqual([p["label"] for p in points], ["12-08 #1", "12-08 #2", "12-10"])
        self.assertEqual([p["uncertain"] for p in points], [False, False, True])

        summary = summarize_trend(points)
        self.assertTrue(summary["has_uncertain"])
        self.assertIn("實際總數未知", summary["headline"])
        self.assertIn("不可直接認定次數退步", summary["warning"])
        self.assertIn("+6.0°", summary["headline"])

    def test_certain_sessions_report_exact_count_and_rom_deltas(self):
        r1 = make_record("c1", started_at="2026-12-08T09:00:00+08:00", complete=2, gap=0, rom=65.0, min_angle=95.0, max_angle=160.0)
        r2 = make_record("c2", started_at="2026-12-10T09:00:00+08:00", complete=4, gap=0, rom=72.0, min_angle=92.0, max_angle=164.0)
        points = build_trend_series([r1, r2], subject_id="patient-001", exercise="knee_extension", side="right")
        summary = summarize_trend(points)
        self.assertFalse(summary["has_uncertain"])
        self.assertEqual(summary["warning"], "")
        self.assertIn("+2 次", summary["headline"])
        self.assertIn("+7.0°", summary["headline"])

    def test_adaptive_advice_personalizes_target_and_reports_insufficient_data(self):
        records = [
            make_record(f"a{i}", started_at=f"2026-12-{8 + i:02d}T09:00:00+08:00",
                        complete=3, gap=0, min_angle=92.0, max_angle=peak, rom=peak - 92.0)
            for i, peak in enumerate((128.0, 132.0, 136.0, 140.0))
        ]
        points = build_trend_series(records, subject_id="patient-001",
                                    exercise="knee_extension", side="right")
        advice = adaptive_advice(points, "knee_extension")
        self.assertTrue(advice["ready"])
        self.assertLess(advice["target_angle"], 155.0)  # 個人化目標低於固定完整目標
        self.assertGreaterEqual(advice["target_factor"], 0.5)
        self.assertIn("個人目標角度", advice["headline"])
        self.assertIn("非診斷", advice["detail"])

        insufficient = adaptive_advice(points[:2], "knee_extension")
        self.assertFalse(insufficient["ready"])
        self.assertIn("紀錄不足", insufficient["headline"])
        self.assertIn("暫用固定目標", insufficient["headline"])


class TrendGuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = RecordStore(Path(self.temp.name))
        self.store.append(make_record("day1", started_at="2026-12-08T09:00:00+08:00",
                                      complete=2, gap=0, min_angle=95.0, max_angle=158.0, rom=63.0))
        self.app = RehabMVP(self.root, store=self.store)
        self.addCleanup(self.app.close)

    def wait_viewer(self):
        deadline = time.monotonic() + 5
        while self.app.viewer.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.app.viewer.busy)
        self.root.update()

    def test_trend_tab_auto_updates_on_new_record_and_jumps_to_history(self):
        self.wait_viewer()
        trend = self.app.trend
        self.assertEqual(len(trend.points), 1)
        self.assertEqual(trend.subject_var.get(), "patient-001")

        # Accepting a new live session auto-updates Tab 03 immediately.
        day2 = make_record("day2", started_at="2026-12-12T10:00:00+08:00",
                           complete=3, gap=0, min_angle=90.0, max_angle=166.0, rom=76.0)
        self.app.viewer.accept_live(VideoAnalysis(day2, {"source_label": "即時鏡頭 1"}, []))
        self.assertEqual(len(trend.points), 2)
        self.assertIn("+1 次", trend.headline_var.get())
        self.assertIn("+13.0°", trend.headline_var.get())

        # Clicking jump button selects that exact record in Tab 02.
        trend.selected_index = 0
        trend._update_inspect_text()
        trend.jump_button.invoke()
        self.root.update()
        self.assertEqual(self.app.notebook.select(), str(self.app.history))
        sel = self.app.viewer.table.selection()
        self.assertEqual(self.app.viewer.visible[int(sel[0])]["record_id"], "day1")

    def test_trend_tab_fits_default_and_minsize_windows(self):
        self.wait_viewer()
        self.root.deiconify()
        self.app.notebook.select(self.app.trend_tab)
        for geo in ("1180x820", "940x680"):
            self.root.geometry(geo)
            self.root.update()
            self.assertTrue(self.app.trend.jump_button.winfo_ismapped())
            self.assertLessEqual(
                self.app.trend.jump_button.winfo_rooty() + self.app.trend.jump_button.winfo_height(),
                self.root.winfo_rooty() + self.root.winfo_height(),
            )
            self.assertGreater(self.app.trend.count_canvas.winfo_height(), 80)
            self.assertGreater(self.app.trend.rom_canvas.winfo_height(), 80)

    def test_switching_exercise_auto_picks_populated_side_and_manual_empty_side_hints(self):
        self.wait_viewer()
        elbow_left = make_record("elbow-l1", started_at="2026-12-09T10:00:00+08:00",
                                 exercise="elbow_flexion_extension", sides=["left"],
                                 complete=5, gap=0, min_angle=60.0, max_angle=165.0, rom=105.0)
        self.app.viewer.accept_live(VideoAnalysis(elbow_left, {"source_label": "即時鏡頭 1"}, []))
        trend = self.app.trend
        # Currently viewing knee_extension right -> switch exercise to elbow -> auto-picks left!
        self.assertEqual(trend.side_var.get(), "本人右側")
        trend.exercise_var.set(EXERCISE_NAMES["elbow_flexion_extension"])
        trend.on_exercise_changed()
        self.assertEqual(trend.side_var.get(), "本人左側")
        self.assertEqual(len(trend.points), 1)

        # Manual switch to empty right side stays on right and hints that left has data.
        trend.side_var.set("本人右側")
        trend.refresh()
        self.assertEqual(trend.side_var.get(), "本人右側")
        self.assertEqual(len(trend.points), 0)
        self.assertIn("本人左側", trend.headline_var.get())

    def test_close_releases_tk_objects_before_worker_gc(self):
        self.wait_viewer()
        # Close a secondary app and verify worker-thread GC does not stall on lingering Tk objects.
        root2 = tk.Tk()
        root2.withdraw()
        app2 = RehabMVP(root2, store=self.store)
        deadline = time.monotonic() + 5
        while app2.viewer.busy and time.monotonic() < deadline:
            root2.update()
            time.sleep(0.01)
        self.assertFalse(app2.viewer.busy)
        app2.close()
        del app2, root2
        started = time.monotonic()
        worker = threading.Thread(target=gc.collect)
        worker.start()
        worker.join(timeout=2.0)
        self.assertFalse(worker.is_alive())
        self.assertLess(time.monotonic() - started, 1.0)


if __name__ == "__main__":
    unittest.main()
