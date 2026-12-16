"""Optional HTML dashboard for rehabilitation records, hosted by pywebview."""

from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import threading

from . import RecordStore, export_records, load_records


WEB_DIR = Path(__file__).with_name("web")
EXERCISE_NAMES = {
    "knee_extension": "坐姿膝關節伸直",
    "elbow_flexion_extension": "坐姿單側屈伸肘",
    "trunk_side_bend": "坐姿軀幹側彎",
}
SIDE_NAMES = {"left": "本人左側", "right": "本人右側", "unknown": "側別未知"}
STATUS_NAMES = {"ok": "可判讀", "limited": "有缺漏", "no_detection": "未偵測到",
                "failed": "處理失敗", "cancelled": "已取消"}


class RecordsApi:
    """Small, validated bridge. The browser never accesses arbitrary Python objects."""

    def __init__(self, store=None):
        # Keep implementation objects private: pywebview walks public members
        # while exposing a js_api object, and native objects can be recursive.
        self._store = store or RecordStore()
        self._records = []
        self._source = "本機紀錄庫"

    def _set_records(self, records, source):
        self._records = deepcopy(records)
        self._source = source
        return self.snapshot()

    def snapshot(self):
        reviewable = [
            item["record_id"]
            for item in self._records
            if self._store.has_session_review(item["record_id"])
        ]
        return {"records": deepcopy(self._records), "source": self._source,
                "exerciseNames": EXERCISE_NAMES, "sideNames": SIDE_NAMES,
                "statusNames": STATUS_NAMES, "reviewableIds": reviewable}

    def load_store(self):
        return self._set_records(self._store.load_all(), str(self._store.records_path))

    def get_start_defaults(self):
        now = datetime.now().astimezone()
        return {"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M"),
                "exercise": "knee_extension"}

    def open_json(self):
        import webview

        paths = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=False,
            file_types=("JSON 紀錄 (*.json)",),
        )
        if not paths:
            return self.snapshot()
        path = Path(paths[0])
        return self._set_records(load_records(path), str(path))

    def export_json(self, record_ids=None):
        import webview

        chosen = set(record_ids or ())
        records = [item for item in self._records if not chosen or item["record_id"] in chosen]
        if not records:
            raise ValueError("目前沒有可匯出的紀錄")
        paths = webview.windows[0].create_file_dialog(
            webview.SAVE_DIALOG, save_filename="復健紀錄.json",
            file_types=("JSON 紀錄 (*.json)",),
        )
        if not paths:
            return {"cancelled": True}
        export_records(records, paths[0])
        return {"cancelled": False, "count": len(records), "path": paths[0]}

    def open_review(self, record_id):
        """Launch the synchronized video+pose review window for one saved record."""
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError("請先選取一筆紀錄")
        record_id = record_id.strip()
        self._store.session_dir(record_id)
        if not self._store.has_session_review(record_id):
            raise ValueError("此筆紀錄沒有對應的影片與逐格證據，無法同步回看")
        subprocess.Popen(
            [sys.executable, "-m", "rehab_records", "review", record_id,
             "--store-dir", str(self._store.root)],
            cwd=Path(__file__).resolve().parents[1],
        )
        return {"opened": True, "record_id": record_id}

    def open_analysis(self, payload, mode):
        """Pass the HTML session draft to the existing analyzer UI without a temp file."""
        if mode not in ("live", "video"):
            raise ValueError("分析方式無效")
        if not isinstance(payload, dict):
            raise ValueError("場次資料格式無效")
        subject = payload.get("subject")
        exercise = payload.get("exercise")
        side = payload.get("side")
        date_value = payload.get("date")
        time_value = payload.get("time")
        checks = payload.get("checks")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("請填寫去識別個案代碼")
        if exercise not in EXERCISE_NAMES:
            raise ValueError("請選擇支援的復健動作")
        valid_sides = {"both"} if exercise == "trunk_side_bend" else {"left", "right"}
        if side not in valid_sides:
            raise ValueError("本人側別與動作不相符")
        if not isinstance(checks, dict) or set(checks) != {"seat", "feet", "view"} or not all(value is True for value in checks.values()):
            raise ValueError("開始前請完成人工準備核對")
        if not isinstance(date_value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value):
            raise ValueError("日期格式須為 YYYY-MM-DD")
        if not isinstance(time_value, str) or not re.fullmatch(r"\d{2}:\d{2}", time_value):
            raise ValueError("請從下拉選單選擇 HH:MM 時間")
        try:
            started_at = datetime.strptime(f"{date_value}T{time_value}", "%Y-%m-%dT%H:%M").astimezone().isoformat(timespec="seconds")
        except ValueError as error:
            raise ValueError("場次日期或時間無效") from error

        context = {"subject": subject.strip(), "exercise": exercise, "side": side,
                   "date": date_value, "time": time_value, "started_at": started_at,
                   "checks": checks}
        child = subprocess.Popen(
            [sys.executable, "-m", "rehab_records", "gui", "--session-json-stdin", "--analysis-mode", mode],
            cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE, text=True,
            encoding="utf-8",
        )
        child.stdin.write(json.dumps(context, ensure_ascii=False))
        child.stdin.close()
        threading.Thread(target=self._refresh_after_analysis, args=(child,), daemon=True).start()
        return {"opened": True}

    def _refresh_after_analysis(self, child):
        child.wait()
        try:
            import webview

            data = self.load_store()
            if webview.windows:
                webview.windows[0].evaluate_js(
                    f"window.receiveRecords({json.dumps(data, ensure_ascii=False)})"
                )
        except Exception:
            # The web window may have closed while the analyzer was running.
            pass


def launch_web():
    """Launch the optional web dashboard; the existing Tk analysis flow stays available."""
    try:
        import webview
    except ImportError as error:
        raise RuntimeError(
            "HTML 工作台需要在目前 Python 環境安裝 pywebview。"
            "可使用 start_records_web.cmd 或安裝環境設定中的 rehab-web 套件組。"
        ) from error

    api = RecordsApi()
    window = webview.create_window(
        "復健紀錄｜健康療癒工作台",
        url=(WEB_DIR / "index.html").as_uri(),
        js_api=api,
        width=1240,
        height=820,
        min_size=(980, 660),
    )
    webview.start(http_server=False)


if __name__ == "__main__":
    try:
        launch_web()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
