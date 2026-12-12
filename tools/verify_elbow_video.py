"""Compare a GUI-exported elbow video result with independent manual annotations."""

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rehab_records.review import load_evidence


def target_spans(trace, event, target_angle):
    """Yield the observed start and end of each continuous time at target."""
    start = last = None
    for frame in trace:
        timestamp, angle = frame["time_ms"], frame["angle_deg"]
        if timestamp < event["start_ms"]:
            continue
        if timestamp > event["end_ms"]:
            break
        if angle is not None and angle <= target_angle:
            if start is None:
                start = timestamp
            last = timestamp
        elif start is not None:
            yield start, last
            start = last = None
    if start is not None:
        yield start, last


def compare(analysis, annotations):
    record, metadata = analysis.record, analysis.metadata
    if record["exercise"] != "elbow_flexion_extension" or record["source"]["kind"] != "model":
        raise ValueError("請使用真人屈伸肘的 GUI 分析證據")
    if annotations["video_sha256"] != metadata["video_sha256"]:
        raise ValueError("人工標註與分析證據的影片 SHA-256 不符")
    side = annotations["side"]
    if side not in ("left", "right") or record["sides"] != [side]:
        raise ValueError("人工標註與分析證據的本人活動側不符")
    tolerance = annotations["tolerance_ms"]
    if type(tolerance) is not int or tolerance < 0:
        raise ValueError("時間容差須為非負整數毫秒")
    settings = metadata["settings"]
    target, hold = settings["target_angle"], settings["hold_ms"]
    if not (type(target) in (int, float) and math.isfinite(target) and 0 <= target < 180
            and type(hold) is int and hold > 0):
        raise ValueError("分析證據的目標肘角或維持時間無效")

    labels = annotations["repetitions"]
    if not isinstance(labels, list):
        raise ValueError("人工標註的 repetitions 須為清單")
    keys = ("start_ms", "hold_start_ms", "hold_end_ms", "end_ms")
    previous_end = 0
    for label in labels:
        start, plateau_start, plateau_end, end = (label[key] for key in keys)
        if (not all(type(label[key]) is int for key in keys)
                or not previous_end <= start < plateau_start <= plateau_end < end <= record["duration_ms"]):
            raise ValueError("人工標註的循環須按時間順序、互不重疊且位於片長內")
        previous_end = end

    complete = [event for event in record["events"] if event["kind"] == "complete"]
    problems = []
    if len(complete) != len(labels):
        problems.append(f"人工標註 {len(labels)} 次，模型確認 {len(complete)} 次")
    rows = []
    for index, (label, event) in enumerate(zip(labels, complete), start=1):
        start_delta = event["start_ms"] - label["start_ms"]
        end_delta = event["end_ms"] - label["end_ms"]
        observed = None
        for start, end in target_spans(analysis.trace, event, target):
            if (end - start >= hold
                    and max(start, label["hold_start_ms"]) <= min(end, label["hold_end_ms"])):
                observed = [start, end]
                break
        if max(abs(start_delta), abs(end_delta)) > tolerance:
            problems.append(f"第 {index} 次的開始或返回超過時間容差")
        if observed is None:
            problems.append(f"第 {index} 次缺少與人工維持段重合的連續達標")
        rows.append(dict(repetition=index, manual_ms=[label["start_ms"], label["end_ms"]],
                         model_ms=[event["start_ms"], event["end_ms"]],
                         start_delta_ms=start_delta, end_delta_ms=end_delta,
                         model_target_span_ms=observed))
    return dict(passed=not problems, video_sha256=metadata["video_sha256"], side=side,
                tolerance_ms=tolerance, expected_complete=len(labels), detected_complete=len(complete),
                repetitions=rows, problems=problems)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotation", type=Path, help="人工標註 JSON")
    parser.add_argument("evidence", type=Path, help="GUI 匯出的分析證據 JSON")
    parser.add_argument("--output", type=Path, help="選填的比對結果 JSON 路徑")
    args = parser.parse_args(argv)
    try:
        with args.annotation.open(encoding="utf-8-sig") as stream:
            annotations = json.load(stream)
        result = compare(load_evidence(args.evidence), annotations)
        output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output is not None:
            args.output.write_text(output, encoding="utf-8")
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(2, f"無法比對：{error}\n")
    print(output, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
