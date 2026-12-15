"""Video analysis dialog with a bounded preview queue and cooperative cancellation."""

from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .elbow import ElbowSettings
from .gui import SIDE_NAMES, format_trunk_angle, release_tk_vars
from .knee import KneeSettings
from .pose_overlay import POSE_LEGEND
from .live_view import configure_live_styles, apply_live_styles
from .preview_support import PreviewSupport
from .trunk import TrunkSettings
from .video import AnalysisCancelled, analyse_video, save_evidence


VIDEO_SIDES = {"本人左側": "left", "本人右側": "right"}


class VideoDialog(PreviewSupport, tk.Toplevel):
    def __init__(self, parent, on_result, *, exercise="knee_extension"):
        descriptions = {
            "knee_extension": ("伸膝", "膝角", "髖、膝、踝", KneeSettings),
            "elbow_flexion_extension": ("屈伸肘", "肘角", "肩、肘、腕", ElbowSettings),
            "trunk_side_bend": ("軀幹側彎", "側彎角", "雙肩、雙髖", TrunkSettings),
        }
        if exercise not in descriptions:
            raise ValueError("此動作尚未支援影片分析")
        super().__init__(parent)
        self.exercise = exercise
        self.is_elbow = exercise == "elbow_flexion_extension"
        self.is_trunk = exercise == "trunk_side_bend"
        self.exercise_label, self.angle_label, joints, self.settings_type = descriptions[exercise]
        self.title(f"{self.exercise_label}影片分析｜試驗版")
        self.geometry(f"{min(1080, self.winfo_screenwidth()-60)}x{min(760, self.winfo_screenheight()-100)}")
        self.minsize(820, 620)
        self.on_result = on_result
        self.running = False
        self.analysis = None
        self.cancel_event = threading.Event()
        self.previews = queue.Queue(maxsize=1)
        self.completed = queue.Queue()
        self.saved = queue.Queue()
        self.saving = False
        self.photo = None
        self.closing = False
        self._preview_png = None
        self._preview_resize_id = None
        self._preview_render_key = None
        self.review_windows = []
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        camera = "正面拍攝" if self.is_trunk else "活動側側拍"
        title_label = ttk.Label(body, text=f"{self.exercise_label}影片分析")
        title_label.pack(anchor="w")
        guide_label = ttk.Label(body, text=f"單人、{camera}，{joints}全程入鏡。請先選擇影片、核對場次與取景，再開始分析。", wraplength=1000)
        guide_label.pack(anchor="w", pady=(3,8))
        body.bind("<Configure>", lambda e: guide_label.configure(wraplength=max(1, e.width-24)))
        row = ttk.Frame(body)
        row.pack(fill="x")
        self.path = tk.StringVar()
        path_entry = ttk.Entry(row, textvariable=self.path)
        path_entry.pack(side="left", fill="x", expand=True)
        self.browse = ttk.Button(row, text="選擇影片…", command=self.choose)
        self.browse.pack(side="right", padx=(6,0))

        workspace = ttk.Frame(body)
        workspace.pack(fill="both", expand=True, pady=(10, 0))
        workspace.columnconfigure(0, weight=1)
        workspace.rowconfigure(0, weight=1)
        self.preview_area = ttk.Frame(workspace, width=1, height=1)
        self.preview_area.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.preview = ttk.Label(self.preview_area, text="選擇影片後開始分析\n影片與復健部位骨架將顯示於此", anchor="center", wraplength=300)
        self.preview.place(relwidth=1, relheight=1)
        self.preview.bind("<Configure>", self._queue_preview_resize)
        ttk.Label(workspace, text=POSE_LEGEND, anchor="center", wraplength=480).grid(row=1, column=0, sticky="ew", pady=(6, 0))
        settings_shell = ttk.Frame(workspace, width=310)
        settings_shell.grid(row=0, column=1, rowspan=2, sticky="ns")
        settings_shell.grid_propagate(False)
        settings_shell.columnconfigure(0, weight=1)
        settings_shell.rowconfigure(0, weight=1)
        self.settings_canvas = tk.Canvas(settings_shell, width=288, highlightthickness=0, background="#E0EDE0")
        self.settings_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(settings_shell, orient="vertical", command=self.settings_canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.settings_canvas.configure(yscrollcommand=scroll.set)
        settings_panel = ttk.Frame(self.settings_canvas)
        settings_window = self.settings_canvas.create_window(0, 0, window=settings_panel, anchor="nw")
        settings_panel.bind("<Configure>", lambda _e: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox("all")))
        self.settings_canvas.bind("<Configure>", lambda e: self.settings_canvas.itemconfigure(settings_window, width=e.width))

        self.values = {}
        self.inputs = [path_entry]
        self._last_path = ""
        defaults = self.settings_type()

        basic_fields = ttk.Frame(settings_panel)
        basic_fields.pack(fill="x", pady=(8, 4))
        basic_entries = [("subject", "個案代碼", "test-person-001")]
        if self.is_trunk:
            angle_fields = (
                ("center_angle", "回正角度上限（度）"),
                ("left_target_angle", "本人左側目標（度）"),
                ("right_target_angle", "本人右側目標（度）"),
            )
        else:
            basic_entries.append(("side", "本人活動側（必選）" if self.is_elbow else "本人側別",
                                  "" if self.is_elbow else "本人右側"))
            angle_fields = (
                ("start_angle", "起始肘角下限（度）" if self.is_elbow else "起始角上限（度）"),
                ("target_angle", "彎肘目標角上限（度）" if self.is_elbow else "伸直目標角（度）"),
            )
        for col, (key, label, default) in enumerate(basic_entries):
            basic_fields.columnconfigure(0, weight=1)
            ttk.Label(basic_fields, text=label).grid(row=col*2, column=0, sticky="w")
            variable = tk.StringVar(value=default)
            widget = (ttk.Combobox(basic_fields, textvariable=variable, values=tuple(VIDEO_SIDES), state="readonly", width=20)
                      if key == "side" else ttk.Entry(basic_fields, textvariable=variable, width=20))
            widget.grid(row=col*2+1, column=0, sticky="ew", pady=(2, 6))
            self.values[key] = variable
            self.inputs.append(widget)

        self.advanced_visible = False
        self.advanced_toggle = ttk.Button(settings_panel, text="▶ 進階設定", command=self.toggle_advanced)
        self.advanced_toggle.pack(anchor="w", pady=(2, 4))
        self.advanced_frame = ttk.LabelFrame(settings_panel, text="進階分析參數", padding=8)
        self.float_fields = tuple(key for key, _ in angle_fields) + ("excursion", "visibility")
        adv_entries = [(key, label, f"{getattr(defaults, key):g}") for key, label in angle_fields]
        adv_entries.extend([
            ("excursion", "啟動幅度（度）", f"{defaults.excursion:g}"),
            ("visibility", "可見度下限", f"{defaults.visibility:g}"),
            ("settle_ms", "階段穩定時間（毫秒）", str(defaults.settle_ms)),

        ])
        if self.is_elbow or self.is_trunk:
            adv_entries.append(("hold_ms", "達標維持（毫秒）", str(defaults.hold_ms)))
        adv_entries.append(("started_at", "紀錄時間（含時區）", datetime.now().astimezone().isoformat(timespec="seconds")))
        for index, (key, label, default) in enumerate(adv_entries):
            r, c = divmod(index, 2)
            if key == "started_at":
                r, c = (index+1)//2, 0
            self.advanced_frame.columnconfigure(c, weight=1)
            ttk.Label(self.advanced_frame, text=label, wraplength=120).grid(row=r * 2, column=c, sticky="w", pady=(3, 0))
            variable = tk.StringVar(value=default)
            widget = ttk.Entry(self.advanced_frame, textvariable=variable, width=9)
            widget.grid(row=r * 2 + 1, column=c, sticky="ew", padx=(0, 8))
            if key == "started_at":
                widget.grid_configure(column=0, columnspan=2)
            self.values[key] = variable
            self.inputs.append(widget)

        self.confirmed = tk.BooleanVar(value=False)
        confirm_text = f"已確認影片為單人坐姿{self.exercise_label}側拍，並選好本人活動側"
        if self.is_trunk:
            self.mirrored = tk.BooleanVar(value=defaults.mirrored)
            mirror_button = ttk.Checkbutton(settings_panel, text="輸入影片已左右鏡像", variable=self.mirrored)
            mirror_button.pack(anchor="w")
            self.inputs.append(mirror_button)
            self.path.trace_add("write", lambda *_: self.mirrored.set(False))
            self.mirrored.trace_add("write", lambda *_: self.confirmed.set(False))
            confirm_text = "已確認影片為單人坐姿正面拍攝，雙肩與雙髖全程可見"
        self.confirm_button = ttk.Checkbutton(settings_panel, text=confirm_text.replace("，", "\n"), variable=self.confirmed)
        self.confirm_button.pack(anchor="w")
        if self.is_elbow:
            self.path.trace_add("write", self.on_elbow_path_changed)
            self.values["side"].trace_add("write", lambda *_: self.confirmed.set(False))

        footer = ttk.Frame(body)
        footer.pack(side="bottom", fill="x", pady=(10, 0), before=workspace)
        self.progress = ttk.Progressbar(footer, mode="determinate")
        self.progress.pack(fill="x")
        initial_message = ("選擇本機影片，確認取景與鏡像設定後開始分析，本人左右側一併記錄。"
                           if self.is_trunk else "選擇本機影片與本人活動側，勾選確認後開始分析。")
        self.message = tk.StringVar(value=initial_message)
        message_label = ttk.Label(footer, textvariable=self.message, wraplength=1000)
        message_label.pack(anchor="w", pady=6)
        footer.bind("<Configure>", lambda e: message_label.configure(wraplength=max(1, e.width-16)))
        actions = ttk.Frame(footer)
        actions.pack(fill="x")
        self.start_button = ttk.Button(actions, text="開始分析", command=self.start)
        self.start_button.pack(side="left")
        self.cancel_button = ttk.Button(actions, text="取消分析", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left", padx=6)
        self.review_button = ttk.Button(actions, text="同步回看", command=self.review, state="disabled")
        self.review_button.pack(side="left", padx=3)
        self.report_button = ttk.Button(actions, text="開啟證據回看…", command=self.open_report)
        self.report_button.pack(side="left", padx=3)
        self.evidence_button = ttk.Button(actions, text="儲存分析證據…", command=self.save_evidence, state="disabled")
        self.evidence_button.pack(side="right")

        configure_live_styles(self)
        apply_live_styles(self)
        title_label.configure(style="LiveTitle.TLabel")
        self.preview_area.configure(style="LivePreview.TFrame")
        self.preview.configure(style="LivePreview.TLabel")
        self.start_button.configure(style="LivePrimary.TButton")
        basic_fields.configure(style="LiveField.TFrame", padding=8)
        for child in basic_fields.winfo_children():
            if isinstance(child, ttk.Label):
                child.configure(style="LiveField.TLabel")
        widgets = [self.settings_canvas, settings_panel]
        while widgets:
            widget = widgets.pop()
            widgets.extend(widget.winfo_children())
            if not isinstance(widget, ttk.Combobox):
                widget.bind("<MouseWheel>", self._scroll_settings)
                widget.bind("<Button-4>", self._scroll_settings)
                widget.bind("<Button-5>", self._scroll_settings)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_id = self.after(60, self.poll)

    def toggle_advanced(self):
        self.advanced_visible = not self.advanced_visible
        if self.advanced_visible:
            self.advanced_frame.pack(fill="x", pady=(0, 6), after=self.advanced_toggle)
            self.advanced_toggle.configure(text="▼ 收合進階設定")
        else:
            self.advanced_frame.pack_forget()
            self.advanced_toggle.configure(text="▶ 進階設定")

    def on_elbow_path_changed(self, *_):
        current = self.path.get()
        if self._last_path and current != self._last_path:
            self.values["side"].set("")
        self.confirmed.set(False)
        self._last_path = current

    def choose(self):
        path=filedialog.askopenfilename(parent=self,title=f"選擇坐姿{self.exercise_label}影片",filetypes=[("影片","*.mp4 *.avi *.mov *.mkv *.m4v"),("所有檔案","*.*")])
        if path:
            self.path.set(path)

    def start(self):
        if self.running or self.saving:
            return
        try:
            side = "both" if self.is_trunk else VIDEO_SIDES.get(self.values["side"].get())
            if side is None:
                raise ValueError("請先選擇影片中活動的本人左側或右側")
            if not self.confirmed.get():
                raise ValueError("請核對正面取景及雙肩、雙髖，勾選確認" if self.is_trunk
                                 else "請先核對側拍坐姿與本人活動側，勾選確認")
            parameters = {key: float(self.values[key].get()) for key in self.float_fields}
            parameters["settle_ms"] = int(self.values["settle_ms"].get())
            if self.is_elbow or self.is_trunk:
                parameters["hold_ms"] = int(self.values["hold_ms"].get())
            if self.is_trunk:
                parameters["mirrored"] = self.mirrored.get()
            settings = self.settings_type(**parameters)
            settings.validate()
            path=self.path.get()
            if not Path(path).is_file():
                raise ValueError("請選擇存在的影片檔案")
            subject=self.values['subject'].get()
            stamp=self.values['started_at'].get()
        except ValueError as error:
            self.message.set(f"無法開始：{error}")
            return
        self._clear_preview("正在載入模型與準備影片…")
        self.running=True
        self.cancel_event.clear()
        self.analysis=None
        for widget in (*self.inputs,self.start_button,self.browse,self.confirm_button,self.evidence_button,self.review_button):
            widget.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.message.set("正在載入模型並分析影片…")
        self.progress.configure(value=0)

        def preview(item):
            try:
                self.previews.get_nowait()
            except queue.Empty:
                pass
            try:
                self.previews.put_nowait(item)
            except queue.Full:
                pass

        def worker():
            try:
                result=analyse_video(path,exercise=self.exercise,side=side,subject_id=subject,settings=settings,
                                     started_at=stamp,progress=preview,cancel=self.cancel_event)
                self.completed.put((result,None))
            except Exception as error:
                self.completed.put((None,error))
        threading.Thread(target=worker,daemon=True).start()

    def cancel(self):
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled")
        self.message.set("正在取消，等待目前影格完成；不會加入中途結果…")

    def poll(self):
        try:
            save_message=self.saved.get_nowait()
        except queue.Empty:
            pass
        else:
            self.saving=False
            self.evidence_button.configure(state="normal")
            self.start_button.configure(state="normal")
            self.message.set(save_message)
        try:
            item=self.previews.get_nowait()
        except queue.Empty:
            pass
        else:
            self._preview_png = item['png']
            self._queue_preview_resize()
            self.progress.configure(value=100*item['frame']/item['total'] if item['total'] else 0)
            angle="未知" if item['angle'] is None else f"{item['angle']:.1f}°"
            if self.exercise == "trunk_side_bend":
                angle = format_trunk_angle(item['angle'])
            self.message.set(f"{item['time_ms']/1000:.1f} 秒 ｜ {self.angle_label} {angle} ｜ {item['phase']}" if not self.cancel_event.is_set() else "正在取消…")
        try:
            result,error=self.completed.get_nowait()
        except queue.Empty:
            pass
        else:
            # The final preview can arrive after this poll has checked the preview queue.
            try:
                self.previews.get_nowait()
            except queue.Empty:
                pass
            self.running=False
            if error is None and self.cancel_event.is_set():
                error=AnalysisCancelled("已取消分析，未加入中途結果，原紀錄保留")
            for widget in (*self.inputs,self.start_button,self.browse,self.confirm_button):
                widget.configure(state="readonly" if isinstance(widget,ttk.Combobox) else "normal")
            self.cancel_button.configure(state="disabled")
            if error is not None:
                self._clear_preview("分析已取消或失敗；可調整設定後重試")
                self.message.set(str(error) if isinstance(error,AnalysisCancelled) else f"分析失敗：{error}；原紀錄保留。")
            else:
                self.analysis=result
                self.progress.configure(value=100)
                self.on_result(result)
                self.evidence_button.configure(state="normal")
                self.review_button.configure(state="normal")
                summary=result.record['summaries']
                if summary:
                    bilateral = result.record.get("exercise") == "trunk_side_bend"
                    details = []
                    for item in summary:
                        side_label = f"{SIDE_NAMES[item['side']]} " if bilateral else ""
                        details.append(f"{side_label}完整 {item['confirmed_complete']}、部分 {item['partial']}、缺漏 {item['gap_segments']}")
                    self.message.set("分析完成，已加入主畫面。" + " ｜ ".join(details) + "。請人工比對。")
                else:
                    self.message.set("分析完成，已加入主畫面。全程未偵測到人物，未產生正常零次小結。")
        self.poll_id=self.after(60,self.poll)

    def save_evidence(self):
        if self.analysis is None or self.saving:
            return
        path=filedialog.asksaveasfilename(parent=self,title="儲存分析證據（含角度時間序列，不含影片）",defaultextension=".json",initialfile=f"{self.exercise_label}分析證據.json",filetypes=[("JSON","*.json")])
        if path:
            self.saving=True
            self.evidence_button.configure(state="disabled")
            self.start_button.configure(state="disabled")
            analysis=self.analysis
            def worker():
                try:
                    save_evidence(analysis,path)
                    self.saved.put(f"已儲存證據：{Path(path).name}（分析報告；紀錄請從主畫面匯出）")
                except (OSError,ValueError) as error:
                    self.saved.put(f"證據儲存失敗：{error}")
            threading.Thread(target=worker,daemon=True).start()

    def review(self):
        if self.analysis is None:return
        from .review import ReviewWindow
        self.review_windows.append(ReviewWindow(self,self.analysis))

    def open_report(self):
        report=filedialog.askopenfilename(parent=self,title="選擇分析證據 JSON（非紀錄清單）",filetypes=[("JSON","*.json")])
        if not report:return
        video=filedialog.askopenfilename(parent=self,title="選擇該次分析的原影片（須通過雜湊核對）",filetypes=[("影片","*.mp4 *.avi *.mov *.mkv *.m4v"),("所有檔案","*.*")])
        if not video:return
        from .review import ReviewWindow
        self.review_windows.append(ReviewWindow(self,video_path=video,report_path=report))

    def close(self):
        if self.saving:
            self.message.set("正在儲存證據，完成後即可關閉。")
            return
        if self.running:
            self.cancel()
            return
        for window in self.review_windows:
            if window.winfo_exists():window.close()
        self.after_cancel(self.poll_id)
        self._clear_preview("")
        self.closing = True
        self.destroy()
        release_tk_vars(self)
