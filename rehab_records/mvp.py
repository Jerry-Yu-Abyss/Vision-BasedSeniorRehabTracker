"""Tkinter MVP preparation flow; synthetic demonstrations never invoke a model."""

from datetime import datetime
import tkinter as tk
from tkinter import ttk
from uuid import uuid4

from . import validate_record
from .gui import EXERCISE_NAMES, RecordViewer


GUIDES = {
    "knee_extension": ("活動側側拍", "同側髖、膝、踝完整入鏡",
                       "屈膝起始 → 小腿伸出 → 到個人目標 → 放回起始",
                       "伸直後停留仍是同一次；只調整腳位不計次。"),
    "elbow_flexion_extension": ("活動側側拍", "同側肩、肘、腕完整入鏡",
                                "手臂放低 → 彎肘朝肩前 → 到個人目標 → 放低伸回",
                                "只抬整條手臂不計次；扶手遮住手腕時保留缺漏。"),
    "trunk_side_bend": ("正面拍攝", "雙肩、雙髖完整入鏡",
                        "坐正 → 向本人一側彎 → 回中 → 換側",
                        "只歪頭不計次；本人左右不隨鏡像反轉。"),
}
CHECKS = ("坐穩，核對椅面與坐姿", "雙腳平放地面", "起始膝部約呈直角（準備參考）")
CHECK_OPTIONS = ("未核對", "已核對", "需調整", "無法確認")


def demo_record(exercise, sides, subject, started_at, limited=True):
    """Build fixed, documented examples, never inferred exercise measurements."""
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
    def __init__(self, root, path=None):
        self.root = root
        self.running = False
        self.timer = None
        self.pending_record = None
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=12)
        self.preparation = ttk.Frame(self.notebook, padding=20)
        history = ttk.Frame(self.notebook)
        self.notebook.add(self.preparation, text="  01  練習準備  ")
        self.notebook.add(history, text="  02  紀錄與小結  ")
        self.history = history
        self.viewer = RecordViewer(root, parent=history)
        root.title("高齡者復健動作紀錄｜Tkinter MVP")
        root.geometry(f"{min(1180, root.winfo_screenwidth()-60)}x{min(820, root.winfo_screenheight()-100)}")
        root.minsize(940, 680)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build_preparation()
        if path:
            self.viewer.load_path(path)
            self.notebook.select(history)

    def build_preparation(self):
        page = self.preparation
        ttk.Label(page, text="準備好，開始這次練習", style="Title.TLabel").pack(anchor="w")
        ttk.Label(page, text="選擇動作與本人側別，核對坐姿，再進入示範或影片分析。",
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
        self.subject = tk.StringVar(value="synthetic-person-001")
        self.stamp = tk.StringVar(value=datetime.now().astimezone().isoformat(timespec="seconds"))
        self.exercise = tk.StringVar(value=EXERCISE_NAMES["knee_extension"])
        self.side = tk.StringVar(value="本人右側")
        self.inputs = []
        fields = (("個案代碼（請使用去識別代碼）", self.subject, None),
                  ("這次的動作", self.exercise, list(EXERCISE_NAMES.values())),
                  ("本人側別", self.side, ["本人左側", "本人右側"]),
                  ("練習時間（含時區；影片請核對拍攝時間）", self.stamp, None))
        for row, (label, variable, values) in enumerate(fields):
            ttk.Label(left, text=label).grid(row=row*2, column=0, sticky="w", pady=(6, 3))
            widget = (ttk.Combobox(left, textvariable=variable, values=values, state="readonly")
                      if values else ttk.Entry(left, textvariable=variable))
            widget.grid(row=row*2+1, column=0, sticky="ew")
            self.inputs.append(widget)
        left.columnconfigure(0, weight=1)
        self.exercise_box, self.side_box = self.inputs[1:3]
        self.exercise_box.bind("<<ComboboxSelected>>", self.change_exercise)
        self.side_box.bind("<<ComboboxSelected>>", lambda event: self.draw_guide())
        checks = ttk.LabelFrame(left, text="開始前，請本人或協助者人工核對", padding=10)
        checks.grid(row=8, column=0, sticky="ew", pady=(16, 0))
        checks.columnconfigure(0, weight=1)
        self.checks = []
        for row, label in enumerate(CHECKS):
            ttk.Label(checks, text=label).grid(row=row, column=0, sticky="w", pady=5)
            variable = tk.StringVar(value=CHECK_OPTIONS[0])
            box = ttk.Combobox(checks, textvariable=variable, values=CHECK_OPTIONS, state="readonly", width=10)
            box.grid(row=row, column=1, padx=(6, 0))
            box.bind("<<ComboboxSelected>>", self.check_changed)
            self.checks.append(variable)
            self.inputs.append(box)
        ttk.Label(left, text="看不清腳踝或地面時，選「無法確認」。\n準備檢核僅保留於本次畫面，不隨紀錄 JSON 匯出。",
                  foreground="#586b7c", wraplength=420).grid(row=9, column=0, sticky="w", pady=(8, 0))
        self.camera = tk.StringVar()
        self.points = tk.StringVar()
        self.sequence = tk.StringVar()
        self.tip = tk.StringVar()
        ttk.Label(right, textvariable=self.camera, font=("Microsoft JhengHei UI", 16, "bold"),
                  foreground="#116d78").pack(anchor="w")
        ttk.Label(right, textvariable=self.points).pack(anchor="w", pady=(4, 8))
        self.canvas = tk.Canvas(right, height=170, background="#eaf2f4", highlightthickness=0)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda event: self.draw_guide())
        ttk.Label(right, text="擺位示意｜非即時影像，未執行姿態辨識", foreground="#586b7c").pack(anchor="w", pady=4)
        ttk.Label(right, textvariable=self.sequence, wraplength=480,
                  font=("Microsoft JhengHei UI", 11, "bold")).pack(anchor="w", pady=(8, 6))
        ttk.Label(right, textvariable=self.tip, wraplength=480).pack(anchor="w")
        self.support = tk.StringVar()
        ttk.Label(right, textvariable=self.support, wraplength=480, foreground="#946018").pack(anchor="w", pady=8)
        demo = ttk.LabelFrame(right, text="先試一次操作流程", padding=10)
        demo.pack(fill="x", pady=(6, 0))
        self.scenario = tk.StringVar(value="含遮擋／缺漏")
        scenario_box = ttk.Combobox(demo, textvariable=self.scenario,
                                    values=["完整循環", "含遮擋／缺漏"], state="readonly", width=20)
        scenario_box.pack(anchor="w")
        self.inputs.append(scenario_box)
        ttk.Label(demo, text="依固定合成事件展示小結，不測量你的動作。",
                  wraplength=440, foreground="#946018").pack(anchor="w", pady=(6, 0))
        footer = ttk.Frame(page)
        footer.pack(side="bottom", fill="x", pady=(12, 0), before=content)
        self.message = tk.StringVar(value="請逐項核對坐姿。調整腳位不會增加次數。")
        ttk.Label(footer, textvariable=self.message, wraplength=1030, foreground="#946018").pack(anchor="w")
        self.progress = ttk.Progressbar(footer, maximum=4, mode="determinate")
        self.progress.pack(fill="x", pady=8)
        actions = ttk.Frame(footer)
        actions.pack(fill="x")
        self.demo_button = ttk.Button(actions, text="開始合成示範", command=self.start_demo)
        self.demo_button.pack(side="left")
        self.video_button = ttk.Button(actions, text="使用伸膝影片…", command=self.start_video)
        self.video_button.pack(side="left", padx=8)
        self.live_button = ttk.Button(actions, text="Camo 即時伸膝…", command=self.start_live)
        self.live_button.pack(side="left", padx=(0, 8))
        self.cancel_button = ttk.Button(actions, text="取消示範", command=self.cancel_demo, state="disabled")
        self.cancel_button.pack(side="left")
        self.history_button = ttk.Button(actions, text="查看紀錄與小結 →", command=lambda: self.notebook.select(self.history))
        self.history_button.pack(side="right")
        self.change_exercise()

    def exercise_key(self):
        return next(key for key, name in EXERCISE_NAMES.items() if name == self.exercise.get())

    def selected_sides(self):
        return ["left", "right"] if self.side.get() == "本人左右側" else ["left" if self.side.get() == "本人左側" else "right"]

    def change_exercise(self, event=None):
        key = self.exercise_key()
        values = ["本人左側", "本人右側", "本人左右側"] if key == "trunk_side_bend" else ["本人左側", "本人右側"]
        self.side_box.configure(values=values)
        if key == "trunk_side_bend":
            self.side.set("本人左右側")
        elif self.side.get() not in values:
            self.side.set("本人右側")
        for variable in self.checks:
            variable.set("未核對")
        camera, points, sequence, tip = GUIDES[key]
        self.camera.set(camera)
        self.points.set(points)
        self.sequence.set(sequence)
        self.tip.set(tip)
        self.support.set("伸膝可使用本機影片或 Camo 即時分析；參數為試驗值，須人工核對。" if key == "knee_extension"
                         else "此動作目前提供合成示範與紀錄查詢；影片辨識尚未接入。")
        self.video_button.configure(state="normal" if key == "knee_extension" and not self.running else "disabled")
        self.live_button.configure(state="normal" if key == "knee_extension" and not self.running else "disabled")
        self.check_changed()
        self.draw_guide()

    def check_changed(self, event=None):
        if all(v.get() == "已核對" for v in self.checks):
            self.message.set("準備項目已人工核對。可開始合成示範，或使用支援的影片分析。")
        else:
            self.message.set("請人工核對坐姿；需調整或無法確認時，先核對腳位、椅面與機位。")

    def draw_guide(self):
        c = self.canvas
        c.delete("all")
        width = max(c.winfo_width(), 320)
        # Keep drawing coordinates consistent as the compact diagram changes height.
        cx = width / 2
        front = self.exercise_key() == "trunk_side_bend"
        color = "#116d78"
        c.create_line(20, 185, width-20, 185, fill="#c3d4da", width=2)
        c.create_rectangle(cx-38, 130, cx+45, 139, fill="#b6cbd2", outline="")
        c.create_line(cx-32, 139, cx-32, 185, cx+38, 185, cx+38, 139, fill="#b6cbd2", width=5)
        c.create_oval(cx-13, 22, cx+13, 48, fill="white", outline=color, width=3)
        if front:
            segments = [(cx, 48, cx, 115), (cx-30, 62, cx+30, 62), (cx-25, 115, cx+25, 115),
                        (cx-30, 62, cx-42, 117), (cx+30, 62, cx+42, 117),
                        (cx-25, 115, cx-30, 180), (cx+25, 115, cx+30, 180)]
            c.create_text(cx-83, 72, text="本人右", fill=color)
            c.create_text(cx+83, 72, text="本人左", fill=color)
        else:
            segments = [(cx, 48, cx, 118), (cx, 118, cx+58, 128), (cx+58, 128, cx+58, 180),
                        (cx+58, 180, cx+80, 180), (cx, 62, cx+18, 96), (cx+18, 96, cx+50, 96)]
            c.create_text(cx-85, 90, text=self.side.get(), fill=color)
        for segment in segments:
            c.create_line(*segment, fill=color, width=5, capstyle="round")
        c.create_text(width-52, 152, text="鏡頭\n正面" if front else "鏡頭\n活動側", fill="#586b7c")
        c.scale("all", 0, 0, 1, 0.8)

    def prepared(self):
        if not all(v.get() == "已核對" for v in self.checks):
            self.message.set("尚未完成準備：請人工核對全部三項；無法確認時先調整機位與腳位。")
            return False
        if self.viewer.busy:
            self.message.set("紀錄正在讀寫，請完成後再開始。")
            return False
        if self.viewer.video_dialog is not None and self.viewer.video_dialog.winfo_exists():
            self.message.set("請先完成並關閉目前的影片分析，再開始新的場次。")
            self.viewer.video_dialog.lift()
            return False
        if self.viewer.live_dialog is not None and self.viewer.live_dialog.winfo_exists():
            self.message.set("請先完成並關閉目前的即時鏡頭，再開始新的場次。")
            self.viewer.live_dialog.lift()
            return False
        return True

    def set_running(self, running):
        self.running = running
        for widget in self.inputs:
            widget.configure(state="disabled" if running else ("readonly" if isinstance(widget, ttk.Combobox) else "normal"))
        self.demo_button.configure(state="disabled" if running else "normal")
        self.video_button.configure(state="normal" if not running and self.exercise_key() == "knee_extension" else "disabled")
        self.live_button.configure(state="normal" if not running and self.exercise_key() == "knee_extension" else "disabled")
        self.cancel_button.configure(state="normal" if running else "disabled")
        # Keep one operation active so a background import cannot replace a new result.
        self.notebook.tab(self.history, state="disabled" if running else "normal")
        self.history_button.configure(state="disabled" if running else "normal")

    def start_demo(self):
        if self.running or not self.prepared():
            return
        try:
            self.pending_record = demo_record(self.exercise_key(), self.selected_sides(), self.subject.get(),
                                               self.stamp.get(), self.scenario.get() == "含遮擋／缺漏")
        except ValueError as error:
            self.message.set(f"無法開始：{error}")
            return
        self.set_running(True)
        self.progress.configure(value=0)
        self.advance_demo(0)

    def advance_demo(self, step):
        self.timer = None
        if not self.running:
            return
        self.progress.configure(value=step)
        if step < 4:
            stages = ("讀取固定合成案例", "展示起始與動作階段", "整理完整、部分與缺漏事件", "產生分側小結")
            self.message.set(f"合成示範 {step+1}/4：{stages[step]}；未執行影像辨識。")
            self.timer = self.root.after(650, lambda: self.advance_demo(step+1))
            return
        record = self.pending_record
        self.pending_record = None
        self.set_running(False)
        self.viewer.set_records([*self.viewer.records, record], "MVP 合成示範")
        self.viewer.table.selection_set(str(len(self.viewer.visible)-1))
        self.viewer.table.see(str(len(self.viewer.visible)-1))
        self.viewer.show_selection()
        self.viewer.feedback.set("合成示範已加入本機清單，尚未寫入檔案；可匯出 JSON 再重開。")
        self.message.set("合成示範完成。可在紀錄頁查看小結；示範不是實際練習結果。")
        self.notebook.select(self.history)

    def cancel_demo(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.pending_record = None
        self.set_running(False)
        self.progress.configure(value=0)
        self.message.set("已取消合成示範，未加入中途結果；原有紀錄保留。")

    def start_video(self):
        if self.running or self.exercise_key() != "knee_extension" or not self.prepared():
            return
        try:
            demo_record(self.exercise_key(), self.selected_sides(), self.subject.get(), self.stamp.get())
        except ValueError as error:
            self.message.set(f"無法開始：{error}")
            return
        self.viewer.open_video()
        dialog = self.viewer.video_dialog
        dialog.values["subject"].set(self.subject.get().strip())
        dialog.values["side"].set(self.side.get())
        dialog.values["started_at"].set(self.stamp.get())
        # The existing dialog separately confirms video framing; preparation alone is insufficient.
        dialog.confirmed.set(False)
        self.message.set("已開啟伸膝影片分析。請選擇影片，再核對影片中的側拍與活動側；分析完成後到紀錄頁查看。")

    def close(self):
        if self.running:
            self.cancel_demo()
        self.viewer.close()

    def start_live(self):
        if self.running or self.exercise_key() != "knee_extension" or not self.prepared():
            return
        if not self.subject.get().strip():
            self.message.set("無法開始：請填寫去識別個案代碼")
            return
        self.viewer.open_live()
        dialog = self.viewer.live_dialog
        dialog.values['subject'].set(self.subject.get().strip())
        dialog.values['side'].set(self.side.get())
        dialog.confirmed.set(False)
        self.message.set("已開啟 Camo 即時伸膝。請在即時畫面核對單人側拍與本人活動側；停止後到紀錄頁查看。")
