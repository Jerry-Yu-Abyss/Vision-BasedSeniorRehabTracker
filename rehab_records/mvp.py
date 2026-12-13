"""Tkinter MVP unified start flow for the three seated rehabilitation exercises."""

from datetime import datetime
import tkinter as tk
from tkinter import ttk
from uuid import uuid4

from . import validate_record
from .contract import _timestamp
from .gui import EXERCISE_NAMES, RecordViewer, release_tk_vars
from .trend_view import TrendView


GUIDES = {
    "knee_extension": ("活動側側拍（鏡頭約髖部高度）", "頭頂至雙腳完整入鏡（避免切頭），同側髖、膝、踝清楚可見",
                       "屈膝起始 → 小腿伸出 → 到個人目標 → 放回起始",
                       "伸直後停留仍是同一次；只調整腳位不計次。"),
    "elbow_flexion_extension": ("活動側側拍", "同側肩、肘、腕完整入鏡",
                                "手臂放低 → 彎肘朝肩前 → 到個人目標 → 放低伸回",
                                "只抬整條手臂不計次；扶手遮住手腕時保留缺漏。"),
    "trunk_side_bend": ("正面拍攝", "雙肩、雙髖完整入鏡",
                        "坐正 → 向本人一側彎 → 回中 → 換側",
                        "只歪頭不計次；本人左右不隨鏡像反轉。"),
}
VIDEO_BUTTON_TEXT = {
    "knee_extension": "使用伸膝影片…",
    "elbow_flexion_extension": "使用屈伸肘影片…",
    "trunk_side_bend": "使用軀幹側彎影片…",
}
LIVE_BUTTON_TEXT = {
    "knee_extension": "Camo 即時伸膝…",
    "elbow_flexion_extension": "Camo 即時屈伸肘…",
    "trunk_side_bend": "Camo 即時軀幹側彎…",
}


def demo_record(exercise, sides, subject, started_at, limited=True):
    """Build fixed, documented examples for contract tests; never invokes a model."""
    if exercise not in GUIDES:
        raise ValueError("請選擇支援的動作")
    if not sides or len(set(sides)) != len(sides) or any(s not in ("left", "right") for s in sides):
        raise ValueError("請選擇本人側別")
    if exercise != "trunk_side_bend" and len(sides) != 1:
        raise ValueError("伸膝及屈伸肘每次只選一側")
    events = []

    def add(kind, side, start, end, reason=None):
        events.append(dict(kind=kind, side=side, start_ms=start, end_ms=end, reason=reason))

    if limited and exercise == "knee_extension":
        add("complete", sides[0], 0, 3000)
        add("partial", sides[0], 4000, 6000, "target_not_reached")
        add("gap", sides[0], 7000, 10000, "occluded")
    elif limited:
        add("gap", sides[0], 1000, 5000, "occluded")
        if exercise == "elbow_flexion_extension" or len(sides) == 2:
            add("complete", sides[-1], 6000, 10000)
    else:
        for index, side in enumerate(sides):
            add("complete", side, index * 5000 + 1000, index * 5000 + 4000)
        if exercise == "knee_extension":
            add("complete", sides[0], 6000, 10000)

    summaries = []
    for side in sides:
        count = sum(e["kind"] == "complete" and e["side"] == side for e in events)
        gaps = sum(e["kind"] == "gap" and e["side"] == side for e in events)
        summaries.append(dict(side=side, confirmed_complete=count,
                              partial=sum(e["kind"] == "partial" and e["side"] == side for e in events),
                              gap_segments=gaps, actual_complete_total=None if gaps else count))
    token = uuid4().hex
    record = dict(schema_version="0.1.0-draft", record_id=f"synthetic-mvp-{token}",
                  session_id=f"synthetic-session-{token}", subject_id=subject.strip(),
                  source=dict(kind="synthetic", reference="MVP 固定合成事件，非攝影機或模型辨識結果"),
                  started_at=started_at, exercise=exercise, sides=list(sides),
                  status="limited" if any(e["kind"] == "gap" for e in events) else "ok",
                  duration_ms=12000, events=events, summaries=summaries, error=None)
    validate_record(record)
    return record


class RehabMVP:
    def __init__(self, root, path=None, store=None):
        self.root = root
        self.store = store
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=12)
        self.preparation = ttk.Frame(self.notebook, padding=20)
        history = ttk.Frame(self.notebook)
        trend_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.preparation, text="  01  開始紀錄  ")
        self.notebook.add(history, text="  02  紀錄與小結  ")
        self.notebook.add(trend_tab, text="  03  跨日趨勢  ")
        self.history = history
        self.trend_tab = trend_tab
        self.viewer = RecordViewer(root, parent=history, store=store)
        self.trend = TrendView(trend_tab, on_select_record=self.open_record_in_history)
        self.trend.pack(fill="both", expand=True)
        self.viewer.on_records_changed = self.trend.set_records
        root.title("高齡者復健動作紀錄｜Tkinter MVP")
        root.geometry(f"{min(1180, root.winfo_screenwidth()-60)}x{min(820, root.winfo_screenheight()-100)}")
        root.minsize(940, 680)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build_preparation()
        if path:
            self.viewer.load_path(path)
            self.notebook.select(history)
        elif store is not None:
            self.viewer.load_store()

    def build_preparation(self):
        page = self.preparation
        ttk.Label(page, text="開始這次復健紀錄", style="Title.TLabel").pack(anchor="w")
        ttk.Label(page, text="選擇動作、本人側別與個案代碼，即可開啟即時鏡頭或匯入影片分析。",
                  foreground="#586b7c").pack(anchor="w", pady=(4, 16))
        content = ttk.Frame(page)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=5)
        content.columnconfigure(1, weight=6)
        content.rowconfigure(0, weight=1)
        left = ttk.Frame(content)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        right = ttk.Frame(content)
        right.grid(row=0, column=1, sticky="nsew")

        self.subject = tk.StringVar(value="test-person-001")
        self.stamp = tk.StringVar(value=datetime.now().astimezone().isoformat(timespec="seconds"))
        self.exercise = tk.StringVar(value=EXERCISE_NAMES["knee_extension"])
        self.side = tk.StringVar(value="本人右側")
        self.inputs = []
        fields = (
            ("這次的動作", self.exercise, list(EXERCISE_NAMES.values())),
            ("本人側別", self.side, ["本人左側", "本人右側"]),
            ("個案代碼（去識別）", self.subject, None),
            ("紀錄時間（含時區；影片可調整）", self.stamp, None),
        )
        for row, (label, variable, values) in enumerate(fields):
            r, c = divmod(row, 2)
            ttk.Label(left, text=label, wraplength=210).grid(row=r * 2, column=c, sticky="w", pady=(6, 3), padx=(0, 8))
            widget = (ttk.Combobox(left, textvariable=variable, values=values, state="readonly")
                      if values else ttk.Entry(left, textvariable=variable))
            widget.grid(row=r * 2 + 1, column=c, sticky="ew", padx=(0, 8))
            self.inputs.append(widget)
        left.columnconfigure(0, weight=1)
        left.columnconfigure(1, weight=1)
        self.exercise_box, self.side_box = self.inputs[0:2]
        self.exercise_box.bind("<<ComboboxSelected>>", self.change_exercise)
        self.side_box.bind("<<ComboboxSelected>>", self.change_side)

        safety = ttk.LabelFrame(left, text="開始前人工提醒", padding=12)
        safety.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        ttk.Label(
            safety,
            text="1. 確認受測者坐穩、雙腳平放地面，椅子穩固無滑動。\n"
                 "2. 依右側示意擺放鏡頭，確認活動部位全程入鏡且畫面單人。\n"
                 "3. 開始後仍可在分析視窗核對畫面，準備調整期間不計次。",
            wraplength=420,
            foreground="#354857",
            justify="left",
        ).pack(anchor="w")

        self.camera = tk.StringVar()
        self.points = tk.StringVar()
        self.sequence = tk.StringVar()
        self.tip = tk.StringVar()
        ttk.Label(right, textvariable=self.camera, font=("Microsoft JhengHei UI", 16, "bold"),
                  foreground="#116d78").pack(anchor="w")
        ttk.Label(right, textvariable=self.points, wraplength=500).pack(anchor="w", pady=(4, 8))
        self.canvas = tk.Canvas(right, height=190, background="#eaf2f4", highlightthickness=0)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda event: self.draw_guide())
        ttk.Label(right, textvariable=self.sequence, wraplength=500,
                  font=("Microsoft JhengHei UI", 11, "bold")).pack(anchor="w", pady=(12, 6))
        ttk.Label(right, textvariable=self.tip, wraplength=500).pack(anchor="w")
        self.support = tk.StringVar()
        ttk.Label(right, textvariable=self.support, wraplength=500, foreground="#946018").pack(anchor="w", pady=10)

        footer = ttk.Frame(page)
        footer.pack(side="bottom", fill="x", pady=(12, 0), before=content)
        self.message = tk.StringVar(value="選好動作、本人側別與個案代碼後，即可開啟即時鏡頭或影片分析。")
        ttk.Label(footer, textvariable=self.message, wraplength=1030, foreground="#946018").pack(anchor="w", pady=(0, 8))
        actions = ttk.Frame(footer)
        actions.pack(fill="x")
        self.live_button = ttk.Button(actions, text="Camo 即時伸膝…", command=self.start_live)
        self.live_button.pack(side="left")
        self.video_button = ttk.Button(actions, text="使用伸膝影片…", command=self.start_video)
        self.video_button.pack(side="left", padx=8)
        self.history_button = ttk.Button(actions, text="查看紀錄與小結 →",
                                         command=lambda: self.notebook.select(self.history))
        self.history_button.pack(side="right")
        self.change_exercise()

    def exercise_key(self):
        return next(key for key, name in EXERCISE_NAMES.items() if name == self.exercise.get())

    def selected_sides(self):
        return ["left", "right"] if self.side.get() == "本人左右側" else ["left" if self.side.get() == "本人左側" else "right"]

    def change_exercise(self, event=None):
        key = self.exercise_key()
        if key == "trunk_side_bend":
            self.side_box.configure(values=["本人左右側"], state="disabled")
            self.side.set("本人左右側")
        else:
            values = ["本人左側", "本人右側"]
            self.side_box.configure(values=values, state="readonly")
            if self.side.get() not in values:
                self.side.set("本人右側")
        camera, points, sequence, tip = GUIDES[key]
        self.camera.set(camera)
        self.points.set(points)
        self.sequence.set(sequence)
        self.tip.set(tip)
        support = {
            "knee_extension": "支援即時鏡頭與本機影片分析；詳細演算法門檻可在分析視窗的「進階設定」調整。",
            "elbow_flexion_extension": "支援即時鏡頭與本機影片分析；已選的本人側別會自動帶入分析視窗。",
            "trunk_side_bend": "支援正面即時鏡頭與本機影片分析，自動同時記錄本人左右側；請在分析視窗核對鏡像設定。",
        }
        self.support.set(support[key])
        self.video_button.configure(text=VIDEO_BUTTON_TEXT[key], state="normal")
        self.live_button.configure(text=LIVE_BUTTON_TEXT[key], state="normal")
        self.message.set("選好動作、本人側別與個案代碼後，即可開啟即時鏡頭或影片分析。")
        self.draw_guide()

    def change_side(self, event=None):
        self.draw_guide()

    def draw_guide(self):
        c = self.canvas
        c.delete("all")
        width = max(c.winfo_width(), 320)
        cx = width / 2
        front = self.exercise_key() == "trunk_side_bend"
        color = "#116d78"
        c.create_line(20, 185, width - 20, 185, fill="#c3d4da", width=2)
        c.create_rectangle(cx - 38, 130, cx + 45, 139, fill="#b6cbd2", outline="")
        c.create_line(cx - 32, 139, cx - 32, 185, cx + 38, 185, cx + 38, 139, fill="#b6cbd2", width=5)
        c.create_oval(cx - 13, 22, cx + 13, 48, fill="white", outline=color, width=3)
        if front:
            segments = [(cx, 48, cx, 115), (cx - 30, 62, cx + 30, 62), (cx - 25, 115, cx + 25, 115),
                        (cx - 30, 62, cx - 42, 117), (cx + 30, 62, cx + 42, 117),
                        (cx - 25, 115, cx - 30, 180), (cx + 25, 115, cx + 30, 180)]
            c.create_text(cx - 83, 72, text="本人右", fill=color)
            c.create_text(cx + 83, 72, text="本人左", fill=color)
        else:
            segments = [(cx, 48, cx, 118), (cx, 118, cx + 58, 128), (cx + 58, 128, cx + 58, 180),
                        (cx + 58, 180, cx + 80, 180), (cx, 62, cx + 18, 96), (cx + 18, 96, cx + 50, 96)]
            c.create_text(cx - 85, 90, text=self.side.get(), fill=color)
        for segment in segments:
            c.create_line(*segment, fill=color, width=5, capstyle="round")
        c.create_text(width - 52, 152, text="鏡頭\n正面" if front else "鏡頭\n活動側", fill="#586b7c")
        c.scale("all", 0, 0, 1, 0.85)

    def _validate_common(self, *, require_timestamp=False):
        subject = self.subject.get().strip()
        if not subject:
            self.message.set("無法開始：請填寫去識別個案代碼")
            return None
        if require_timestamp:
            try:
                _timestamp(self.stamp.get(), "started_at")
            except ValueError as error:
                self.message.set(f"無法開始：{error}")
                return None
        if self.viewer.busy:
            self.message.set("紀錄正在讀寫，請完成後再開始。")
            return None
        return subject

    def start_video(self):
        exercise = self.exercise_key()
        subject = self._validate_common(require_timestamp=True)
        if subject is None:
            return
        dialog = self.viewer.open_video(exercise=exercise)
        if dialog is None:
            self.message.set(self.viewer.feedback.get())
            return
        dialog.values["subject"].set(subject)
        dialog.values["started_at"].set(self.stamp.get())
        if exercise != "trunk_side_bend":
            dialog.values["side"].set(self.side.get())
        dialog.confirmed.set(False)
        guide = ("請選擇影片並核對正面取景與鏡像設定。" if exercise == "trunk_side_bend"
                 else "請選擇影片並核對側拍取景後開始分析。")
        self.message.set(f"已開啟{dialog.exercise_label}影片分析。{guide}")

    def start_live(self):
        exercise = self.exercise_key()
        subject = self._validate_common(require_timestamp=False)
        if subject is None:
            return
        dialog = self.viewer.open_live(exercise=exercise)
        if dialog is None:
            self.message.set(self.viewer.feedback.get())
            return
        dialog.values["subject"].set(subject)
        if exercise != "trunk_side_bend":
            dialog.values["side"].set(self.side.get())
        dialog.confirmed.set(False)
        guide = ("請核對正面取景、雙肩雙髖與鏡像設定後再開始。" if exercise == "trunk_side_bend"
                 else "請核對單人側拍取景與本人活動側後再開始。")
        self.message.set(f"已開啟 Camo 即時{dialog.exercise_label}。{guide}停止後到紀錄頁查看。")

    def open_record_in_history(self, record_id):
        self.notebook.select(self.history)
        self.viewer.focus_record(record_id)

    def close(self):
        trend = self.trend
        self.viewer.close()
        if self.viewer.closed:
            self.viewer.on_records_changed = None
            if trend is not None:
                trend.on_select_record = None
            release_tk_vars(trend, self, release_root=True)
