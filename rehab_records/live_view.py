"""Tk live-preview dialog; all Tk state stays on the main thread."""

import tkinter as tk
from tkinter import ttk

from .knee import KneeSettings
from .live import BACKENDS, CameraSession, validate_camera_input

REASONS = {"no_detection": "未偵測到人物", "keypoints_missing": "髖／膝／踝不完整或不可見",
           "unreadable_view": "畫面有多人，無法判定對象"}


class LiveDialog(tk.Toplevel):
    def __init__(self, parent, on_result, can_start=lambda: True):
        super().__init__(parent)
        self.title("Camo 即時伸膝｜試驗版")
        self.geometry("900x760")
        self.minsize(820, 680)
        self.on_result = on_result
        self.can_start = can_start
        self.running = False
        self.session = None
        self.closing = False
        self.photo = None
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Camo 即時姿態與伸膝", font=("Microsoft JhengHei UI", 18, "bold")).pack(anchor="w")
        ttk.Label(body, text="先在 Camo Studio 確認手機畫面，再以單人、活動側側拍，讓髖／膝／踝完整入鏡。",
                  wraplength=850).pack(anchor="w", pady=5)
        fields = ttk.Frame(body)
        fields.pack(fill="x")
        self.values = {}
        self.inputs = []
        entries = (("subject", "個案代碼", "test-person-001", None),
                   ("side", "本人活動側", "本人右側", ["本人左側", "本人右側"]),
                   ("index", "鏡頭索引（本機 Camo 為 1）", "1", None),
                   ("backend", "擷取後端", BACKENDS[0], BACKENDS),
                   ("start_angle", "起始角上限（度）", "100", None),
                   ("target_angle", "伸直目標角（度）", "155", None),
                   ("excursion", "啟動幅度（度）", "15", None),
                   ("visibility", "可見度下限", "0.65", None))
        for i, (key, label, default, choices) in enumerate(entries):
            row, column = divmod(i, 4)
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label).grid(row=row * 2, column=column, sticky="w", pady=(4, 0))
            variable = tk.StringVar(value=default)
            widget = (ttk.Combobox(fields, textvariable=variable, values=choices, state="readonly", width=20)
                      if choices else ttk.Entry(fields, textvariable=variable, width=20))
            widget.grid(row=row * 2 + 1, column=column, sticky="ew", padx=(0, 8))
            self.values[key] = variable
            self.inputs.append(widget)
        self.confirmed = tk.BooleanVar(value=False)
        self.confirm_button = ttk.Checkbutton(body, text="已確認單人坐姿伸膝側拍，並核對本人活動側", variable=self.confirmed)
        self.confirm_button.pack(anchor="w", pady=8)
        ttk.Label(body, text="沿用影片版試驗參數與計次規則；尚非臨床驗證。不自動錄影；本場次停止後可加入紀錄並匯出 JSON。",
                  wraplength=850, foreground="#946018").pack(anchor="w")
        footer = ttk.Frame(body)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        self.metrics = tk.StringVar(value="角度 — ｜ 可確認完整 — ｜ 姿態辨識尚未開始")
        ttk.Label(footer, textvariable=self.metrics, font=("Microsoft JhengHei UI", 12, "bold"), wraplength=850).pack(anchor="w")
        self.message = tk.StringVar(value="本機已驗證 MSMF 可讀取 Camo；索引可能隨裝置變動，黑畫面時先核對 Camo 連線。")
        ttk.Label(footer, textvariable=self.message, wraplength=850).pack(anchor="w", pady=6)
        actions = ttk.Frame(footer)
        actions.pack(fill="x")
        self.start_button = ttk.Button(actions, text="開始即時分析", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text="停止並加入紀錄", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.cancel_button = ttk.Button(actions, text="取消本場次", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left")
        self.preview = ttk.Label(body, text="手機畫面與可見姿態骨架將顯示於此", anchor="center")
        self.preview.pack(fill="both", expand=True, pady=8)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_id = self.after(60, self.poll)

    def set_running(self, running):
        self.running = running
        for widget in (*self.inputs, self.confirm_button, self.start_button):
            widget.configure(state="disabled" if running else "readonly" if isinstance(widget, ttk.Combobox) else "normal")
        for widget in (self.stop_button, self.cancel_button):
            widget.configure(state="normal" if running else "disabled")

    def start(self):
        if self.running:
            return
        try:
            if not self.can_start():
                raise ValueError("紀錄正在讀寫，請完成後再開始")
            if not self.confirmed.get():
                raise ValueError("請先勾選側拍與本人活動側確認")
            index = int(self.values['index'].get())
            backend = self.values['backend'].get()
            side = "left" if self.values['side'].get() == "本人左側" else "right"
            subject = self.values['subject'].get().strip()
            settings = KneeSettings(**{key: float(self.values[key].get()) for key in
                ('start_angle', 'target_angle', 'excursion', 'visibility')})
            validate_camera_input(index, backend, side, subject, settings)
            self.session = CameraSession(index=index, backend=backend, side=side, subject_id=subject, settings=settings)
        except Exception as error:
            self.message.set(f"無法開始：{error}")
            return
        self.photo = None
        self.preview.configure(image="", text="正在連接鏡頭並載入姿態模型…")
        self.metrics.set("角度 — ｜ 可確認完整 — ｜ 等待影像")
        self.set_running(True)
        self.message.set("正在連接 Camo 與載入模型；可隨時取消，請保持手機 App 開啟。")

    def stop(self):
        if self.running:
            self.session.stop()
            self.stop_button.configure(state="disabled")
            self.message.set("正在停止並釋放鏡頭；完成後加入本次小結…")

    def cancel(self):
        if self.running:
            self.session.stop(discard=True)
            self.stop_button.configure(state="disabled")
            self.cancel_button.configure(state="disabled")
            self.message.set("正在取消並釋放鏡頭；不加入本場次，原有紀錄保留。")

    def poll(self):
        if self.running:
            preview, outcome = self.session.poll()
            if preview is not None and self.session.stop_at is None:
                self.photo = tk.PhotoImage(data=preview['png'])
                self.preview.configure(image=self.photo, text="")
                angle = "未知" if preview['angle'] is None else f"{preview['angle']:.1f}°"
                self.metrics.set(f"膝角 {angle} ｜ 可確認完整 {preview['complete']} 次 ｜ {preview['phase']}")
                reason = REASONS.get(preview['reason'], "可見關鍵點可判讀，請人工核對側拍與動作")
                self.message.set(f"{preview['time_ms']/1000:.1f} 秒 ｜ 分析 {preview['fps']:.1f} FPS ｜ {reason}")
            if outcome is not None:
                result, error = outcome
                self.set_running(False)
                self.photo = None
                self.preview.configure(image="", text="鏡頭已停止；可重新開始新場次")
                if error:
                    self.metrics.set("本場次未產生有效小結")
                    self.message.set(f"分析失敗：{error}。原有紀錄保留，可重試。")
                elif result is None:
                    self.metrics.set("本場次未加入紀錄")
                    self.message.set("已取消或尚未取得影像，未加入本場次；原有紀錄保留。")
                else:
                    self.on_result(result)
                    summary = result.record['summaries']
                    self.metrics.set((f"完整 {summary[0]['confirmed_complete']} 次 ｜ 部分 {summary[0]['partial']} 次 ｜ 缺漏 {summary[0]['gap_segments']} 段"
                                      if summary else "全程未偵測到人物；沒有有效計次小結"))
                    self.message.set("已加入紀錄與小結；尚未寫入檔案，請回主畫面核對並匯出 JSON。")
        if self.closing and not self.running:
            self.destroy()
            return
        self.poll_id = self.after(60, self.poll)

    def close(self):
        if self.running:
            self.closing = True
            self.cancel()
            return
        self.after_cancel(self.poll_id)
        self.destroy()
