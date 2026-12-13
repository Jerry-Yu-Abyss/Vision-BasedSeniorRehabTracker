"""Validate draft records without importing a pose model or GUI objects."""

from datetime import date, datetime
import json
import math
import os
from pathlib import Path
import re
import tempfile


LEGACY_SCHEMA_VERSION = "0.1.0-draft"
SCHEMA_VERSION = "0.2.0-draft"
SUPPORTED_SCHEMA_VERSIONS = (LEGACY_SCHEMA_VERSION, SCHEMA_VERSION)
EXERCISES = ("knee_extension", "elbow_flexion_extension", "trunk_side_bend")
SIDES = ("left", "right")
STATUSES = ("ok", "limited", "no_detection", "failed", "cancelled")
GAP_REASONS = ("occluded", "keypoints_missing", "unreadable_view", "no_detection",
               "incomplete_cycle")
TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?"
    r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
)


class RecordValidationError(ValueError):
    """A field path and a reason that can be presented to a caller."""


def _require(condition, path, message):
    if not condition:
        raise RecordValidationError(f"{path}: {message}")


def _object(value, fields, path):
    _require(isinstance(value, dict), path, "必須是物件")
    missing = set(fields) - value.keys()
    extra = value.keys() - set(fields)
    _require(not missing, path, "缺少欄位 " + ", ".join(sorted(missing)))
    _require(not extra, path, "未知欄位 " + ", ".join(sorted(map(str, extra))))


def _text(value, path):
    _require(isinstance(value, str) and bool(value.strip()), path, "必須是非空字串")
    _require(value == value.strip(), path, "不可有前後空白")


def _choice(value, choices, path):
    _require(isinstance(value, str) and value in choices, path,
             "必須是 " + ", ".join(choices))


def _integer(value, path, minimum=0):
    # bool is an int subclass; accepting it would turn JSON true into one count.
    _require(type(value) is int and value >= minimum, path,
             f"必須是大於或等於 {minimum} 的整數（不可使用布林值）")


def _timestamp(value, path):
    _require(isinstance(value, str) and TIMESTAMP.fullmatch(value) is not None,
             path, "必須是含秒與時區的 ISO 8601 時間")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise RecordValidationError(f"{path}: 無效日期或時區") from error
    return parsed


def _angle_value(value, path, upper):
    _require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= upper,
             path, f"必須是 0–{upper} 之間的有限數值（不可使用布林值）")
    return float(value)


def validate_record(record, *, path="record"):
    """Raise RecordValidationError for an invalid record; never repair counts."""
    _object(record, (
        "schema_version", "record_id", "session_id", "subject_id", "source",
        "started_at", "exercise", "sides", "status", "duration_ms", "events",
        "summaries", "error",
    ), path)
    _choice(record["schema_version"], SUPPORTED_SCHEMA_VERSIONS, f"{path}.schema_version")
    is_v2 = record["schema_version"] == SCHEMA_VERSION
    for key in ("record_id", "session_id", "subject_id"):
        _text(record[key], f"{path}.{key}")
    source = record["source"]
    _object(source, ("kind", "reference"), f"{path}.source")
    _choice(source["kind"], ("synthetic", "model"), f"{path}.source.kind")
    _text(source["reference"], f"{path}.source.reference")
    _timestamp(record["started_at"], f"{path}.started_at")
    _choice(record["exercise"], EXERCISES, f"{path}.exercise")
    sides = record["sides"]
    _require(isinstance(sides, list) and 1 <= len(sides) <= 2,
             f"{path}.sides", "必須包含一個或兩個本人側別")
    for side in sides:
        _choice(side, SIDES, f"{path}.sides")
    _require(len(sides) == len(set(sides)), f"{path}.sides", "側別不可重複")
    _require(record["exercise"] == "trunk_side_bend" or len(sides) == 1,
             f"{path}.sides", "伸膝及屈伸肘每筆只選一側")
    status = record["status"]
    _choice(status, STATUSES, f"{path}.status")
    _integer(record["duration_ms"], f"{path}.duration_ms")
    events = record["events"]
    _require(isinstance(events, list), f"{path}.events", "必須是事件陣列")

    if status in ("no_detection", "failed", "cancelled"):
        _require(events == [], f"{path}.events", "沒有有效小結時事件必須為空")
        _require(record["summaries"] is None, f"{path}.summaries",
                 "未偵測到、失敗或取消時必須為 null，不可冒充正常零次")
        if status == "failed":
            _object(record["error"], ("code", "message"), f"{path}.error")
            for key in ("code", "message"):
                _text(record["error"][key], f"{path}.error.{key}")
        else:
            _require(record["error"] is None, f"{path}.error", "此狀態必須為 null")
        return

    _integer(record["duration_ms"], f"{path}.duration_ms", minimum=1)
    _require(record["error"] is None, f"{path}.error", "有效小結不可含處理錯誤")
    counts = {side: {"complete": 0, "partial": 0, "gap": 0} for side in sides}
    previous = None
    for index, event in enumerate(events):
        event_path = f"{path}.events[{index}]"
        _object(event, ("kind", "side", "start_ms", "end_ms", "reason"), event_path)
        kind = event["kind"]
        _choice(kind, ("complete", "partial", "gap"), f"{event_path}.kind")
        _choice(event["side"], (*sides, "unknown") if kind == "gap" else sides,
                 f"{event_path}.side")
        _integer(event["start_ms"], f"{event_path}.start_ms")
        _integer(event["end_ms"], f"{event_path}.end_ms")
        _require(event["start_ms"] < event["end_ms"] <= record["duration_ms"],
                 event_path, "需符合 0 <= start_ms < end_ms <= duration_ms")
        if previous is not None:
            _require(event["start_ms"] >= previous["end_ms"], event_path,
                     "事件須依時間排序且不可重疊")
            _require(not (kind == previous["kind"] == "gap"
                          and event["start_ms"] == previous["end_ms"]),
                     event_path, "連續缺漏須合併成一段，不可逐影格累加")
        if kind == "complete":
            _require(event["reason"] is None, f"{event_path}.reason", "完整事件為 null")
        elif kind == "partial":
            _choice(event["reason"], ("target_not_reached",), f"{event_path}.reason")
        else:
            _choice(event["reason"], GAP_REASONS, f"{event_path}.reason")
        affected = sides if event["side"] == "unknown" else (event["side"],)
        for side in affected:
            counts[side][kind] += 1
        previous = event

    has_gap = any(event["kind"] == "gap" for event in events)
    _require((status == "limited") == has_gap, f"{path}.status",
             "有缺漏須為 limited；無缺漏須為 ok")
    summaries = record["summaries"]
    _require(isinstance(summaries, list) and len(summaries) == len(sides),
             f"{path}.summaries", "每個選定側別須有且只有一份小結")
    seen = set()
    summary_fields = (
        ("side", "confirmed_complete", "partial", "gap_segments", "actual_complete_total",
         "min_angle_deg", "max_angle_deg", "rom_deg")
        if is_v2 else
        ("side", "confirmed_complete", "partial", "gap_segments", "actual_complete_total")
    )
    angle_upper = 90 if record["exercise"] == "trunk_side_bend" else 180
    for index, summary in enumerate(summaries):
        summary_path = f"{path}.summaries[{index}]"
        _object(summary, summary_fields, summary_path)
        side = summary["side"]
        _choice(side, sides, f"{summary_path}.side")
        _require(side not in seen, f"{summary_path}.side", "側別小結不可重複")
        seen.add(side)
        for field, kind in (("confirmed_complete", "complete"), ("partial", "partial"),
                            ("gap_segments", "gap")):
            _integer(summary[field], f"{summary_path}.{field}")
            _require(summary[field] == counts[side][kind], f"{summary_path}.{field}",
                     f"與事件不一致，應為 {counts[side][kind]}")
        total = summary["actual_complete_total"]
        if counts[side]["gap"]:
            _require(total is None, f"{summary_path}.actual_complete_total",
                     "此側有缺漏，實際完整總數必須為 null（未知），不可填 0 或已確認數")
        else:
            _integer(total, f"{summary_path}.actual_complete_total")
            _require(total == counts[side]["complete"],
                     f"{summary_path}.actual_complete_total", "無缺漏時須等於可確認完整次數")
        if is_v2:
            raw_angles = (summary["min_angle_deg"], summary["max_angle_deg"], summary["rom_deg"])
            if all(value is None for value in raw_angles):
                continue
            _require(all(value is not None for value in raw_angles), summary_path,
                     "min_angle_deg、max_angle_deg、rom_deg 須同時為數值或同時為 null")
            min_deg = _angle_value(raw_angles[0], f"{summary_path}.min_angle_deg", angle_upper)
            max_deg = _angle_value(raw_angles[1], f"{summary_path}.max_angle_deg", angle_upper)
            rom_deg = _angle_value(raw_angles[2], f"{summary_path}.rom_deg", angle_upper)
            _require(min_deg <= max_deg, f"{summary_path}.max_angle_deg",
                     "max_angle_deg 不可小於 min_angle_deg")
            _require(abs(rom_deg - (max_deg - min_deg)) <= 0.11, f"{summary_path}.rom_deg",
                     "rom_deg 須等於 max_angle_deg - min_angle_deg（容許 0.1° 四捨五入誤差）")


def validate_records(records):
    """Validate a JSON array, including unique record IDs within this export."""
    _require(isinstance(records, list), "records", "必須是紀錄陣列")
    seen = set()
    for index, record in enumerate(records):
        validate_record(record, path=f"records[{index}]")
        record_id = record["record_id"]
        _require(record_id not in seen, f"records[{index}].record_id", "紀錄 ID 重複")
        seen.add(record_id)


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, key, "JSON 欄位重複")
        result[key] = value
    return result


def _invalid_constant(value):
    raise RecordValidationError(f"JSON: 不允許 {value}")


def load_records(path):
    """Read a UTF-8 JSON record or array, rejecting duplicate keys and NaN."""
    with Path(path).open(encoding="utf-8-sig") as stream:
        value = json.load(stream, object_pairs_hook=_json_object,
                          parse_constant=_invalid_constant)
    records = [value] if isinstance(value, dict) else value
    validate_records(records)
    return records


def export_records(records, path):
    """Validate the whole array, then atomically replace one JSON export file."""
    validate_records(records)
    serialized = json.dumps(records, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    destination = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=destination.parent, prefix=".rehab-",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def select_records(records, *, subject_id, local_date, exercise, side):
    """Filter all four keys; dates use each record's stored UTC offset."""
    validate_records(records)
    _text(subject_id, "query.subject_id")
    _choice(exercise, EXERCISES, "query.exercise")
    _choice(side, SIDES, "query.side")
    _require(isinstance(local_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", local_date),
             "query.local_date", "必須是 YYYY-MM-DD")
    try:
        date.fromisoformat(local_date)
    except ValueError as error:
        raise RecordValidationError("query.local_date: 無效日期") from error
    return [record for record in records
            if record["subject_id"] == subject_id
            and _timestamp(record["started_at"], "started_at").date().isoformat() == local_date
            and record["exercise"] == exercise and side in record["sides"]]
