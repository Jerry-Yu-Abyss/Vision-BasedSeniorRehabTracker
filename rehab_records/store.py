"""Single local record library with atomic JSON persistence and trend queries."""

from copy import deepcopy
from pathlib import Path
import re

from .contract import (
    EXERCISES,
    SIDES,
    RecordValidationError,
    _timestamp,
    export_records,
    load_records,
    validate_record,
    validate_records,
)


DEFAULT_STORE_DIR = Path(__file__).resolve().parents[1] / ".collab-local" / "rehab_store"
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


class RecordStore:
    """Persist and query validated rehabilitation records in one local directory."""

    def __init__(self, root=DEFAULT_STORE_DIR):
        self.root = Path(root)
        self.records_path = self.root / "records.json"
        self.sessions_dir = self.root / "sessions"

    def session_dir(self, record_id):
        """Return a safe per-session directory path for Step 3 video/trace artifacts."""
        if not isinstance(record_id, str) or not SAFE_ID.fullmatch(record_id):
            raise RecordValidationError("record_id 包含不支援的路徑字元")
        return self.sessions_dir / record_id

    def load_all(self):
        if not self.records_path.exists():
            return []
        return load_records(self.records_path)

    def replace_all(self, records):
        snapshot = deepcopy(records)
        validate_records(snapshot)
        self.root.mkdir(parents=True, exist_ok=True)
        export_records(snapshot, self.records_path)
        return snapshot

    def append(self, record):
        entry = deepcopy(record)
        validate_record(entry)
        existing = self.load_all()
        updated = [*existing, entry]
        validate_records(updated)
        self.root.mkdir(parents=True, exist_ok=True)
        export_records(updated, self.records_path)
        return updated

    def delete(self, record_id):
        existing = self.load_all()
        remaining = [item for item in existing if item["record_id"] != record_id]
        if len(remaining) == len(existing):
            return False
        self.replace_all(remaining)
        return True

    def subjects(self):
        return sorted({record["subject_id"] for record in self.load_all()})

    def query(self, *, subject_id=None, local_date=None, exercise=None, side=None):
        """Filter records by any combination of optional keys, sorted chronologically."""
        if exercise is not None and exercise not in EXERCISES:
            raise RecordValidationError("query.exercise: 不支援的動作")
        if side is not None and side not in SIDES:
            raise RecordValidationError("query.side: 不支援的側別")
        if local_date is not None and not (isinstance(local_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", local_date)):
            raise RecordValidationError("query.local_date: 必須是 YYYY-MM-DD")
        matches = []
        for record in self.load_all():
            stamp = _timestamp(record["started_at"], "started_at")
            if subject_id is not None and record["subject_id"] != subject_id:
                continue
            if local_date is not None and stamp.date().isoformat() != local_date:
                continue
            if exercise is not None and record["exercise"] != exercise:
                continue
            if side is not None and side not in record["sides"]:
                continue
            matches.append((stamp, record))
        matches.sort(key=lambda item: (item[0], item[1]["record_id"]))
        return [record for _, record in matches]

    def trend_series(self, subject_id, exercise, side):
        """Return chronological per-session metrics (counts + ROM) for one subject/exercise/side."""
        if not isinstance(subject_id, str) or not subject_id.strip():
            raise RecordValidationError("trend.subject_id: 必須是非空字串")
        records = self.query(subject_id=subject_id.strip(), exercise=exercise, side=side)
        points = []
        for record in records:
            stamp = _timestamp(record["started_at"], "started_at")
            summary = None
            if record["summaries"] is not None:
                summary = next((item for item in record["summaries"] if item["side"] == side), None)
            points.append(dict(
                record_id=record["record_id"],
                started_at=record["started_at"],
                local_date=stamp.date().isoformat(),
                status=record["status"],
                confirmed_complete=summary["confirmed_complete"] if summary else None,
                partial=summary["partial"] if summary else None,
                gap_segments=summary["gap_segments"] if summary else None,
                actual_complete_total=summary["actual_complete_total"] if summary else None,
                min_angle_deg=summary.get("min_angle_deg") if summary else None,
                max_angle_deg=summary.get("max_angle_deg") if summary else None,
                rom_deg=summary.get("rom_deg") if summary else None,
                uncertain=(summary is None or summary["actual_complete_total"] is None),
            ))
        return points
