"""Check the draft data boundary against A's independent synthetic answers."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from rehab_records import (
    RecordValidationError, export_records, load_records, select_records,
    validate_record, validate_records,
)
from rehab_records.__main__ import main


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "Ｂ研究區" / "jerry-yu-abyss" / "介面範例"


class RecordContractTests(unittest.TestCase):
    def setUp(self):
        self.t2 = load_records(EXAMPLES / "t2.json")[0]

    def test_all_published_examples_validate_and_are_marked_synthetic(self):
        for path in EXAMPLES.glob("*.json"):
            with self.subTest(file=path.name):
                records = load_records(path)
                self.assertTrue(records)
                self.assertTrue(all(r["source"]["kind"] == "synthetic" for r in records))

    def test_t2_matches_reference_and_distinguishes_unknown_from_zero(self):
        self.assertEqual(self.t2["summaries"], [{
            "side": "right", "confirmed_complete": 1, "partial": 1,
            "gap_segments": 1, "actual_complete_total": None,
        }])
        for false_total in (0, 1, True):
            record = deepcopy(self.t2)
            record["summaries"][0]["actual_complete_total"] = false_total
            with self.subTest(total=false_total), self.assertRaisesRegex(
                    RecordValidationError, "actual_complete_total"):
                validate_record(record)

    def test_t7_keeps_uncertainty_on_the_affected_side(self):
        record = load_records(EXAMPLES / "t7-side-specific.json")[0]
        left, right = record["summaries"]
        self.assertEqual((left["confirmed_complete"], left["gap_segments"],
                          left["actual_complete_total"]), (0, 1, None))
        self.assertEqual((right["confirmed_complete"], right["gap_segments"],
                          right["actual_complete_total"]), (1, 0, 1))

    def test_unknown_side_gap_makes_both_selected_sides_uncertain(self):
        record = load_records(EXAMPLES / "t7-side-specific.json")[0]
        record["events"][0]["side"] = "unknown"
        with self.assertRaisesRegex(RecordValidationError, "gap_segments"):
            validate_record(record)
        record["summaries"][1].update(gap_segments=1, actual_complete_total=None)
        validate_record(record)
        self.assertEqual(sum(event["kind"] == "gap" for event in record["events"]), 1)

    def test_unavailable_states_do_not_claim_normal_zero_counts(self):
        records = load_records(EXAMPLES / "states.json")
        self.assertEqual(records[0]["summaries"][0]["actual_complete_total"], 0)
        for record in records[1:]:
            with self.subTest(status=record["status"]):
                self.assertIsNone(record["summaries"])
                record["summaries"] = deepcopy(records[0]["summaries"])
                with self.assertRaisesRegex(RecordValidationError, "summaries"):
                    validate_record(record)

    def test_failed_requires_error_and_other_statuses_forbid_it(self):
        records = load_records(EXAMPLES / "states.json")
        for record in records:
            record["error"] = None if record["status"] == "failed" else {
                "code": "TEST_FAILURE", "message": "synthetic failure",
            }
            with self.subTest(status=record["status"]), self.assertRaisesRegex(
                    RecordValidationError, "error"):
                validate_record(record)

    def test_missing_unknown_and_versioned_fields_are_rejected(self):
        mutations = [
            (lambda r: r.pop("record_id"), "record_id"),
            (lambda r: r.update(extra=1), "extra"),
            (lambda r: r.update(schema_version="1.0.0"), "schema_version"),
            (lambda r: r["source"].update(kind="real"), "source.kind"),
            (lambda r: r.update(subject_id=" "), "subject_id"),
            (lambda r: r.update(sides=["right", "right"]), "sides"),
            (lambda r: r.update(sides=["right", "left"]), "sides"),
            (lambda r: r.update(sides=[[]]), "sides"),
            (lambda r: r.update(exercise=[]), "exercise"),
            (lambda r: r.update(events={}), "events"),
            (lambda r: r.update(summaries=None), "summaries"),
        ]
        for mutate, field in mutations:
            record = deepcopy(self.t2)
            mutate(record)
            with self.subTest(field=field), self.assertRaisesRegex(RecordValidationError, field):
                validate_record(record)

    def test_count_types_and_contradictory_summaries_are_rejected(self):
        for value in (True, 1.0, -1, "1", None, 2):
            record = deepcopy(self.t2)
            record["summaries"][0]["confirmed_complete"] = value
            with self.subTest(value=value), self.assertRaisesRegex(
                    RecordValidationError, "confirmed_complete"):
                validate_record(record)

    def test_timestamp_requires_real_date_and_explicit_offset(self):
        for value in ("2026-12-10", "2026-12-10T10:00:00", "2026-02-30T10:00:00+08:00",
                      "2026-12-10T10:00:00+24:00", "2026-12-10T10:00:00+00:60", None):
            record = deepcopy(self.t2)
            record["started_at"] = value
            with self.subTest(value=value), self.assertRaisesRegex(
                    RecordValidationError, "started_at"):
                validate_record(record)

    def test_event_ranges_order_and_reasons_are_rejected_when_invalid(self):
        mutations = [
            (lambda r: r["events"][0].update(start_ms=True), "start_ms"),
            (lambda r: r["events"][0].update(start_ms=-1), "start_ms"),
            (lambda r: r["events"][0].update(end_ms=13000), "events"),
            (lambda r: r["events"][0].update(end_ms=0), "events"),
            (lambda r: r["events"][1].update(start_ms=2000), "events"),
            (lambda r: r["events"].reverse(), "events"),
            (lambda r: r["events"][0].update(side="unknown"), "side"),
            (lambda r: r["events"][0].update(reason="occluded"), "reason"),
            (lambda r: r["events"][1].update(reason=None), "reason"),
            (lambda r: r["events"][2].update(reason="target_not_reached"), "reason"),
        ]
        for mutate, field in mutations:
            record = deepcopy(self.t2)
            mutate(record)
            with self.subTest(field=field), self.assertRaisesRegex(RecordValidationError, field):
                validate_record(record)

    def test_contiguous_gap_cannot_be_counted_once_per_frame(self):
        record = deepcopy(self.t2)
        record["events"][-1]["end_ms"] = 9000
        record["events"].append({"kind": "gap", "side": "right", "start_ms": 9000,
                                 "end_ms": 10000, "reason": "occluded"})
        record["summaries"][0]["gap_segments"] = 2
        with self.assertRaisesRegex(RecordValidationError, "連續缺漏"):
            validate_record(record)

    def test_status_cannot_hide_gap_or_invent_one(self):
        record = deepcopy(self.t2)
        record["status"] = "ok"
        with self.assertRaisesRegex(RecordValidationError, "status"):
            validate_record(record)
        record = load_records(EXAMPLES / "states.json")[0]
        record["status"] = "limited"
        with self.assertRaisesRegex(RecordValidationError, "status"):
            validate_record(record)

    def test_duplicate_record_and_side_summary_are_rejected(self):
        with self.assertRaisesRegex(RecordValidationError, "record_id"):
            validate_records([self.t2, deepcopy(self.t2)])
        record = load_records(EXAMPLES / "t7-side-specific.json")[0]
        record["summaries"][1] = deepcopy(record["summaries"][0])
        with self.assertRaisesRegex(RecordValidationError, "side"):
            validate_record(record)

    def test_t8_export_reopen_and_query_preserve_all_four_filters(self):
        records = load_records(EXAMPLES / "t8-records.json")
        other_subject = deepcopy(self.t2)
        other_subject.update(record_id="synthetic-other-person", subject_id="synthetic-person-002")
        records.append(other_subject)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "records.json"
            export_records(records, path)
            reopened = load_records(path)
            self.assertEqual(reopened, records)
            base = dict(subject_id="synthetic-person-001", local_date="2026-12-10", side="right")
            knee = select_records(reopened, exercise="knee_extension", **base)
            elbow = select_records(reopened, exercise="elbow_flexion_extension", **base)
            self.assertEqual([r["record_id"] for r in knee], ["synthetic-t2"])
            self.assertEqual([r["record_id"] for r in elbow], ["synthetic-t4"])
            self.assertEqual(knee[0]["summaries"][0], self.t2["summaries"][0])
            self.assertEqual(elbow[0]["summaries"][0], {
                "side": "right", "confirmed_complete": 1, "partial": 0,
                "gap_segments": 0, "actual_complete_total": 1,
            })

    def test_query_uses_record_local_date_and_returns_all_matches_or_empty(self):
        second = deepcopy(self.t2)
        second.update(record_id="synthetic-next-session", started_at="2026-12-10T00:01:00+08:00")
        base = dict(subject_id=self.t2["subject_id"], local_date="2026-12-10",
                    exercise="knee_extension", side="right")
        self.assertEqual(len(select_records([self.t2, second], **base)), 2)
        self.assertEqual(select_records([self.t2], **{**base, "side": "left"}), [])
        for field, value in (("local_date", "2026-02-30"), ("local_date", "20261210"),
                             ("exercise", "unknown"), ("side", "mirror_left")):
            with self.subTest(field=field), self.assertRaises(RecordValidationError):
                select_records([self.t2], **{**base, field: value})

    def test_invalid_export_keeps_existing_file_and_no_temp_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "records.json"
            export_records([self.t2], path)
            before = path.read_bytes()
            invalid = deepcopy(self.t2)
            invalid["summaries"][0]["actual_complete_total"] = 0
            with self.assertRaises(RecordValidationError):
                export_records([invalid], path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(folder).glob(".rehab-*.tmp")), [])
            with mock.patch("rehab_records.contract.os.replace", side_effect=OSError("locked")):
                with self.assertRaisesRegex(OSError, "locked"):
                    export_records([], path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(folder).glob(".rehab-*.tmp")), [])
            export_records([], path)
            self.assertEqual(load_records(path), [])

    def test_json_duplicate_keys_nan_and_bad_root_are_rejected(self):
        for text in ('{"schema_version":"old","schema_version":"0.1.0-draft"}',
                     '[NaN]', '[Infinity]', 'null', '42', '[1]', '{broken'):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "bad.json"
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_records(path)

    def test_utf8_bom_is_accepted_on_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bom.json"
            path.write_text(json.dumps(self.t2, ensure_ascii=False), encoding="utf-8-sig")
            self.assertEqual(load_records(path), [self.t2])

    def test_cli_validate_export_query_and_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            output_path = str(Path(folder) / "export.json")
            for arguments in (
                ["validate", str(EXAMPLES / "t2.json")],
                ["export", str(EXAMPLES / "t8-records.json"), "--output", output_path],
            ):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(main(arguments), 0)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["query", output_path, "--subject", "synthetic-person-001",
                                       "--date", "2026-12-10", "--exercise",
                                       "elbow_flexion_extension", "--side", "right"]), 0)
            self.assertEqual([r["record_id"] for r in json.loads(output.getvalue())], ["synthetic-t4"])
            errors = io.StringIO()
            with redirect_stderr(errors):
                self.assertEqual(main(["validate", str(Path(folder) / "missing.json")]), 1)
            self.assertIn("錯誤", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
