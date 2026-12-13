"""Tests for 0.2.0-draft ROM summaries, RecordStore persistence, and GUI integration."""

from copy import deepcopy
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from rehab_records import (
    LEGACY_SCHEMA_VERSION,
    RecordStore,
    RecordValidationError,
    SCHEMA_VERSION,
    validate_record,
)
from rehab_records.elbow import ElbowCounter
from rehab_records.knee import KneeCounter, KneeSettings
from rehab_records.mvp import RehabMVP
from rehab_records.trunk import TrunkCounter, TrunkSettings
from rehab_records.video import VideoAnalysis


def make_v2_record(
    record_id="rec-001",
    *,
    subject_id="patient-001",
    started_at="2026-12-10T09:00:00+08:00",
    exercise="knee_extension",
    sides=None,
    complete=1,
    gap=0,
    min_angle=92.0,
    max_angle=162.0,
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
            side=side,
            confirmed_complete=c,
            partial=0,
            gap_segments=g,
            actual_complete_total=None if g else c,
            min_angle_deg=min_angle,
            max_angle_deg=max_angle,
            rom_deg=rom,
        ))
    record = dict(
        schema_version=SCHEMA_VERSION,
        record_id=record_id,
        session_id=f"sess-{record_id}",
        subject_id=subject_id,
        source=dict(kind="model", reference="test-fixture"),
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


class ContractV2RomTests(unittest.TestCase):
    def test_schema_versions_and_valid_rom_records(self):
        self.assertEqual(LEGACY_SCHEMA_VERSION, "0.1.0-draft")
        self.assertEqual(SCHEMA_VERSION, "0.2.0-draft")
        rec = make_v2_record()
        validate_record(rec)
        # All-null ROM is valid when no angles were observed.
        null_rom = make_v2_record(min_angle=None, max_angle=None, rom=None)
        validate_record(null_rom)

    def test_invalid_rom_values_are_rejected(self):
        cases = [
            (dict(min_angle_deg=90.0, max_angle_deg=160.0, rom_deg=None), "同時為數值或同時為 null"),
            (dict(min_angle_deg=160.0, max_angle_deg=90.0, rom_deg=70.0), "不可小於"),
            (dict(min_angle_deg=90.0, max_angle_deg=160.0, rom_deg=50.0), "rom_deg"),
            (dict(min_angle_deg=True, max_angle_deg=160.0, rom_deg=159.0), "min_angle_deg"),
            (dict(min_angle_deg=90.0, max_angle_deg=181.0, rom_deg=91.0), "max_angle_deg"),
            (dict(min_angle_deg=-1.0, max_angle_deg=50.0, rom_deg=51.0), "min_angle_deg"),
        ]
        for patch, regex in cases:
            with self.subTest(patch=patch):
                rec = make_v2_record()
                rec["summaries"][0].update(patch)
                with self.assertRaisesRegex(RecordValidationError, regex):
                    validate_record(rec)

        trunk = make_v2_record(exercise="trunk_side_bend", min_angle=0.0, max_angle=25.0, rom=25.0)
        trunk["summaries"][0].update(max_angle_deg=95.0, rom_deg=95.0)
        with self.assertRaisesRegex(RecordValidationError, "max_angle_deg"):
            validate_record(trunk)

    def test_counters_emit_accurate_rom_summaries(self):
        knee = KneeCounter("left", KneeSettings(settle_ms=0))
        for i, angle in enumerate([88.4, 120.0, 162.6, 90.0]):
            knee.step(i * 200, angle)
        ks = knee.finish(1000)
        self.assertEqual((ks["min_angle_deg"], ks["max_angle_deg"], ks["rom_deg"]), (88.4, 162.6, 74.2))

        elbow = ElbowCounter("right")
        for i, angle in enumerate([162.0, 162.0, 162.0, 120.0, 68.5, 68.5, 68.5, 160.0, 160.0, 160.0]):
            elbow.step(i * 100, angle)
        es = elbow.finish(1100)
        self.assertEqual((es["min_angle_deg"], es["max_angle_deg"], es["rom_deg"]), (68.5, 162.0, 93.5))

        # Trunk with left bend only (no negative angles) keeps right ROM as None.
        trunk = TrunkCounter(TrunkSettings(settle_ms=100))
        for i, angle in enumerate([5.0, 15.0, 23.4, 10.0]):
            trunk.step(i * 100, angle)
        left, right = trunk.finish(500)
        self.assertEqual((left["min_angle_deg"], left["max_angle_deg"], left["rom_deg"]), (5.0, 23.4, 18.4))
        self.assertEqual((right["min_angle_deg"], right["max_angle_deg"], right["rom_deg"]), (None, None, None))


class RecordStoreTests(unittest.TestCase):
    def test_append_query_delete_and_trend_series(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RecordStore(Path(folder))
            self.assertEqual(store.load_all(), [])
            r2 = make_v2_record("rec-day2", started_at="2026-12-12T10:00:00+08:00",
                                complete=1, gap=1, min_angle=90.0, max_angle=166.0, rom=76.0)
            r1 = make_v2_record("rec-day1", started_at="2026-12-08T10:00:00+08:00",
                                complete=2, gap=0, min_angle=95.0, max_angle=158.0, rom=63.0)
            r_other = make_v2_record("rec-other", subject_id="patient-002",
                                     started_at="2026-12-09T10:00:00+08:00")
            store.append(r2)
            store.append(r1)
            store.append(r_other)

            self.assertEqual(len(store.load_all()), 3)
            self.assertEqual(store.subjects(), ["patient-001", "patient-002"])
            with self.assertRaisesRegex(RecordValidationError, "record_id"):
                store.append(r1)

            # Query sorts chronologically even though day2 was appended before day1.
            queried = store.query(subject_id="patient-001", exercise="knee_extension", side="right")
            self.assertEqual([r["record_id"] for r in queried], ["rec-day1", "rec-day2"])

            series = store.trend_series("patient-001", "knee_extension", "right")
            self.assertEqual([p["local_date"] for p in series], ["2026-12-08", "2026-12-12"])
            self.assertEqual([p["rom_deg"] for p in series], [63.0, 76.0])
            self.assertEqual([p["uncertain"] for p in series], [False, True])
            self.assertIsNone(series[1]["actual_complete_total"])

            self.assertTrue(store.delete("rec-other"))
            self.assertFalse(store.delete("missing-id"))
            self.assertEqual(store.subjects(), ["patient-001"])

    def test_session_dir_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RecordStore(Path(folder))
            self.assertEqual(store.session_dir("video-abc123"), Path(folder) / "sessions" / "video-abc123")
            for bad in ("../escape", "a/b", "", "a b"):
                with self.assertRaises(RecordValidationError):
                    store.session_dir(bad)


class StoreGuiIntegrationTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = RecordStore(Path(self.temp.name))
        self.store.append(make_v2_record("initial-1", min_angle=92.0, max_angle=160.0, rom=68.0))
        self.app = RehabMVP(self.root, store=self.store)
        self.addCleanup(self.app.close)

    def wait_viewer(self):
        deadline = time.monotonic() + 5
        while self.app.viewer.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.app.viewer.busy)
        self.root.update()

    def test_gui_autoloads_store_displays_rom_and_autosaves_new_analysis(self):
        self.wait_viewer()
        viewer = self.app.viewer
        self.assertTrue(viewer.viewing_store)
        self.assertEqual(len(viewer.records), 1)
        self.assertEqual(viewer.metrics["rom_deg"].get(), "68.0°")
        self.assertIn("ROM 68.0°", viewer.detail.get("1.0", "end"))

        new_rec = make_v2_record("live-new-2", started_at="2026-12-13T09:00:00+08:00",
                                 min_angle=90.0, max_angle=165.0, rom=75.0)
        viewer.accept_live(VideoAnalysis(new_rec, {"source_label": "即時鏡頭 1"}, []))
        self.assertFalse(viewer.has_unsaved_model_records)
        self.assertIn("已自動保存至本機紀錄庫", viewer.feedback.get())
        self.assertEqual(len(self.store.load_all()), 2)
        self.assertEqual(viewer.metrics["rom_deg"].get(), "75.0°")

    def test_store_write_failure_keeps_memory_record_and_flags_unsaved(self):
        self.wait_viewer()
        viewer = self.app.viewer
        failing = make_v2_record("video-fail-save")
        with mock.patch.object(self.store, "append", side_effect=OSError("disk full")):
            viewer.accept_video(VideoAnalysis(failing, {"video_filename": "a.mp4"}, []))
        self.assertTrue(viewer.has_unsaved_model_records)
        self.assertIn("寫入本機庫失敗" if "寫入" in viewer.feedback.get() else "失敗", viewer.feedback.get())
        self.assertEqual(len(viewer.records), 2)


if __name__ == "__main__":
    unittest.main()
