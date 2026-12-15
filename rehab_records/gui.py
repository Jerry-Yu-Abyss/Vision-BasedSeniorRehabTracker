"""Interactive viewer for the B record contract; all Tk updates stay on the UI thread."""

from copy import deepcopy
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import weakref

from . import RecordStore, export_records, load_records, validate_records


EXERCISE_NAMES = {"knee_extension": "坐姿膝關節伸直",
                  "elbow_flexion_extension": "坐姿單側屈伸肘",
                  "trunk_side_bend": "坐姿軀幹側彎"}
SIDE_NAMES = {"left": "本人左側", "right": "本人右側", "unknown": "側別未知"}
STATUS_NAMES = {"ok": "可判讀", "limited": "有缺漏", "no_detection": "未偵測到",
                "failed": "處理失敗", "cancelled": "已取消"}
REASON_NAMES = {"occluded": "關鍵部位遮擋", "keypoints_missing": "關鍵點缺漏",
                "unreadable_view": "視角無法判讀", "no_detection": "未偵測到人物",
                "incomplete_cycle": "循環尚未結束", "target_not_reached": "未達目標便返回"}
EXAMPLES = Path(__file__).resolve().parents[1] / "Ｂ研究區" / "jerry-yu-abyss" / "介面範例"
DEMOS = {"同日不同動作（T8）": "t8-records.json", "側彎分側缺漏（T7）": "t7-side-specific.json",
         "零次、未偵測到、失敗與取消": "states.json"}
ALL = "全部"


def display_count(value):
    return "未知" if value is None else str(value)


def display_rom(summary):
    rom = summary.get("rom_deg")
    return "未提供" if rom is None else f"{rom:.1f}°"


def format_trunk_angle(angle):
    if angle is None:
        return "未知"
    if round(angle, 1) == 0:
        return "0.0°"
    return f"{SIDE_NAMES['left' if angle > 0 else 'right']} {abs(angle):.1f}°"


def release_tk_vars(*objects, release_root=False):
    """Drop Tk references on the UI thread after destroy to prevent off-thread GC stalls/aborts."""
    tk_types = (tk.Variable, tk.Misc, tk.Image)
    for obj in objects:
        if obj is None:
            continue
        if release_root:
            node = obj
            while isinstance(node, tk.Misc):
                parent = getattr(node, "master", None)
                if getattr(node, "tk", None) is not None:
                    node.tk = None
                if parent is not None:
                    node.master = None
                node = parent
        for name, value in list(vars(obj).items()):
            if name in ("tk", "_w", "master"):
                continue
            if isinstance(value, tk_types):
                setattr(obj, name, None)
            elif isinstance(value, dict) and any(isinstance(item, tk_types) for item in value.values()):
                value.clear()
            elif isinstance(value, list) and any(isinstance(item, tk_types) for item in value):
                value.clear()


class RecordViewer(ttk.Frame):
    def __init__(self, root, parent=None, store=None):
        super().__init__(parent if parent is not None else root, padding=10)
        self.root = root
        self.store = store
        self.records = []
        self.visible = []
        self.busy = False
        self.closed = False
        self.has_unsaved_model_records = False
        self.viewing_store = False
        self.dev_visible = False
        self.session_analyses = {}
        self.review_windows = []
        self._dialogs = weakref.WeakSet()
        self.on_records_changed = None
        self._worker = None
        self._task_callback = None
        self.results = queue.Queue()
        self.pack(fill="both", expand=True)
        root.title("復健動作紀錄｜影片驗證版")
        root.geometry(f"{min(1120, root.winfo_screenwidth()-60)}x{min(740, root.winfo_screenheight()-120)}")
        root.minsize(900, 620)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft JhengHei UI", 11), background="#f5f7fb")
        style.configure("Title.TLabel", font=("Microsoft JhengHei UI", 18, "bold"), foreground="#19364b")
        style.configure("Metric.TLabel", font=("Microsoft JhengHei UI", 18, "bold"), foreground="#116d78")
        style.configure("TButton", padding=(10, 7))
        style.configure("TNotebook.Tab", padding=(12, 8))
        style.configure("Treeview", rowheight=30, background="white", fieldbackground="white")
        style.configure("Treeview.Heading", padding=6, font=("Microsoft JhengHei UI", 11, "bold"))
        style.map("Treeview", background=[("selected", "#d8edef")], foreground=[("selected", "#19364b")])
        ttk.Label(self, text="復健動作紀錄", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text="載入紀錄 → 選擇條件 → 檢視小結與缺漏 → 匯出驗證", foreground="#586b7c").pack(anchor="w", pady=(2, 6))
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")
        self.store_button = None
        if self.store is not None:
            self.store_button = ttk.Button(toolbar, text="回到本機庫", command=self.load_store)
            self.store_button.pack(side="left", padx=(0, 6))
        self.open_button = ttk.Button(toolbar, text="開啟 JSON…", command=self.open_file)
        self.open_button.pack(side="left")
        self.review_button = ttk.Button(toolbar, text="同步回看所選紀錄", command=self.review_selected, state="disabled")
        self.review_button.pack(side="left", padx=(6, 0))
        self.dev_toggle = ttk.Button(toolbar, text="▶ 開發範例", command=self.toggle_dev_bar)
        self.dev_toggle.pack(side="left", padx=6)
        self.video_dialog = None
        self.live_dialog = None
        self.export_button = ttk.Button(toolbar, text="匯出目前清單…", command=self.save_file, state="disabled")
        self.export_button.pack(side="right")

        self.dev_bar = ttk.Frame(self)
        ttk.Label(self.dev_bar, text="內建合成範例（驗證用）：", foreground="#586b7c").pack(side="left")
        self.demo = tk.StringVar(value=next(iter(DEMOS)))
        self.demo_box = ttk.Combobox(self.dev_bar, textvariable=self.demo, values=list(DEMOS), state="readonly", width=30)
        self.demo_box.pack(side="left", padx=(4, 6))
        self.demo_button = ttk.Button(self.dev_bar, text="載入範例", command=self.load_demo)
        self.demo_button.pack(side="left")

        self.source = tk.StringVar(value="尚未載入資料")
        self.source_label = ttk.Label(self, textvariable=self.source, wraplength=1040, foreground="#946018")
        self.source_label.pack(anchor="w", pady=(6, 6))

        filters = ttk.LabelFrame(self, text="查詢條件", padding=6)
        filters.pack(fill="x")
        self.filters = {}
        self.boxes = {}
        for column, (key, label) in enumerate((("subject", "個案代碼"), ("date", "紀錄日期"),
                                                ("exercise", "動作"), ("side", "本人側別"))):
            filters.columnconfigure(column, weight=1)
            ttk.Label(filters, text=label).grid(row=0, column=column, sticky="w")
            variable = tk.StringVar(value=ALL)
            box = ttk.Combobox(filters, textvariable=variable, values=[ALL], state="readonly", width=24)
            box.grid(row=1, column=column, sticky="ew", padx=(0, 8), pady=(4, 0))
            box.bind("<<ComboboxSelected>>", lambda event: self.apply_filters())
            self.filters[key], self.boxes[key] = variable, box
        ttk.Button(filters, text="清除條件", command=self.reset_filters).grid(row=1, column=4)

        self.match_label = tk.StringVar(value="尚無紀錄，請載入範例或 JSON。")
        ttk.Label(self, textvariable=self.match_label).pack(anchor="w", pady=(6, 4))
        # Share the remaining height: larger fonts must not push event details
        # below the window on a 1024x768 display.
        results = ttk.Frame(self)
        results.pack(fill="both", expand=True)
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1, minsize=45)
        results.rowconfigure(4, weight=2, minsize=80)
        table_frame = ttk.Frame(results)
        table_frame.grid(row=0, column=0, sticky="nsew")
        columns = ("date", "exercise", "side", "status", "complete", "gap")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", height=3, selectmode="browse")
        for key, title, width in zip(columns, ("日期／時間", "動作", "本人側別", "狀態", "可確認完整", "缺漏段"),
                                     (190, 230, 170, 110, 110, 90)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=75, stretch=True)
        self.table.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.bind("<<TreeviewSelect>>", self.show_selection)

        self.selected_title = tk.StringVar(value="選擇一筆紀錄查看結果")
        ttk.Label(results, textvariable=self.selected_title, font=("Microsoft JhengHei UI", 11, "bold")).grid(
            row=1, column=0, sticky="w", pady=(8, 4))
        cards = ttk.Frame(results)
        cards.grid(row=2, column=0, sticky="ew")
        self.metrics = {}
        for column, (key, title) in enumerate((("confirmed_complete", "可確認完整（次）"), ("partial", "部分完成（次）"),
                                               ("gap_segments", "缺漏（段）"), ("actual_complete_total", "實際完整總數（次）"),
                                               ("rom_deg", "活動度 ROM"))):
            cards.columnconfigure(column, weight=1)
            card = ttk.LabelFrame(cards, text=title, padding=6)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, 6))
            self.metrics[key] = tk.StringVar(value="—")
            ttk.Label(card, textvariable=self.metrics[key], style="Metric.TLabel").pack(anchor="w")
        self.notice = tk.StringVar(value="")
        ttk.Label(results, textvariable=self.notice, foreground="#9a5017", wraplength=1040).grid(
            row=3, column=0, sticky="w", pady=4)
        detail_frame = ttk.LabelFrame(results, text="事件與來源", padding=6)
        detail_frame.grid(row=4, column=0, sticky="nsew")
        self.detail = tk.Text(detail_frame, height=3, wrap="word", font=("Microsoft JhengHei UI", 10),
                              background="white", relief="flat", state="disabled")
        self.detail.pack(side="left", fill="both", expand=True)
        detail_scroll = ttk.Scrollbar(detail_frame, command=self.detail.yview)
        detail_scroll.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.feedback = tk.StringVar(value="就緒。請從「01 開始紀錄」開啟分析，或在此載入既有 JSON 紀錄。")
        self.feedback_label = ttk.Label(self, textvariable=self.feedback, wraplength=1040)
        self.feedback_label.pack(anchor="w", pady=(6, 0))
        self.feedback_label.pack_configure(side="bottom", fill="x", before=results)
        if parent is not None:
            self.configure(padding=10)
            for widget in self.winfo_children():
                if isinstance(widget, ttk.Label):
                    widget.pack_configure(pady=3)
        self.poll_id = root.after(50, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.live_dialog is not None and self.live_dialog.winfo_exists():
            self.live_dialog.close()
            if self.live_dialog.winfo_exists():
                self.root.after(100, self.close)
                return
        if self.video_dialog is not None and self.video_dialog.winfo_exists():
            if self.video_dialog.running or self.video_dialog.saving:
                self.video_dialog.close()
                self.root.after(100,self.close)
                return
            self.video_dialog.close()
        for window in self.review_windows:
            if window.winfo_exists():
                window.close()
        self.closed = True
        self.root.after_cancel(self.poll_id)
        worker = self._worker
        self._worker = None
        self._task_callback = None
        self.on_records_changed = None
        root = self.root
        dialogs = list(self._dialogs)
        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)
        root.destroy()
        release_tk_vars(self, root, *dialogs, release_root=True)

    def task(self, operation, success, message):
        if self.busy:
            return
        if self.live_dialog is not None and self.live_dialog.winfo_exists() and self.live_dialog.running:
            self.feedback.set("請先停止即時分析，再讀寫紀錄。")
            return
        self.busy = True
        self._task_callback = success
        for button in (self.open_button, self.demo_button, self.export_button, self.store_button):
            if button is not None:
                button.configure(state="disabled")
        self.feedback.set(message)
        self.feedback_label.configure(foreground="#586b7c")
        results = self.results

        def worker():
            try:
                results.put((operation(), None))
            except Exception as error:
                results.put((None, str(error)))
        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def poll(self):
        try:
            result, error = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            success = self._task_callback
            self._task_callback = None
            self._worker = None
            self.busy = False
            self.open_button.configure(state="normal")
            self.demo_button.configure(state="normal")
            if self.store_button is not None:
                self.store_button.configure(state="normal")
            if error is not None:
                self.feedback.set(f"操作失敗：{error}。原有紀錄已保留，可重新選擇檔案。")
                self.feedback_label.configure(foreground="#b32d2e")
            elif success is not None:
                success(result)
            self.export_button.configure(state="normal" if self.visible else "disabled")
        if not self.closed:
            self.poll_id = self.root.after(50, self.poll)

    def toggle_dev_bar(self):
        self.dev_visible = not self.dev_visible
        if self.dev_visible:
            self.dev_bar.pack(fill="x", pady=(6, 0), before=self.source_label)
            self.dev_toggle.configure(text="▼ 開發範例")
        else:
            self.dev_bar.pack_forget()
            self.dev_toggle.configure(text="▶ 開發範例")

    def _confirm_replace_unsaved(self):
        if not self.has_unsaved_model_records:
            return True
        return bool(messagebox.askyesno(
            "覆蓋尚未匯出的紀錄？",
            "目前清單包含尚未匯出的分析紀錄，載入新檔案將覆蓋現有清單。確定繼續嗎？",
            parent=self.root,
        ))

    def load_store(self):
        if self.store is None:
            return
        if not self._confirm_replace_unsaved():
            return
        store = self.store
        self.task(store.load_all, self._apply_store_records, "正在載入本機紀錄庫…")

    def _apply_store_records(self, records):
        self.viewing_store = True
        self.set_records(records, str(self.store.records_path), mark_saved=True, from_store=True)
        if not records:
            self.feedback.set("本機紀錄庫目前為空；開始分析後將自動保存於此。")

    def load_path(self, path):
        self.task(lambda: load_records(path),
                  lambda records: self.set_records(records, str(path), mark_saved=True, from_store=False),
                  "正在載入並驗證資料…")

    def open_video(self, *, exercise="knee_extension"):
        if self.busy:
            self.feedback.set("紀錄正在讀寫，請完成後再開啟影片分析。")
            return
        if self.live_dialog is not None and self.live_dialog.winfo_exists():
            self.feedback.set("請先關閉即時鏡頭，再使用影片分析。")
            self.live_dialog.lift()
            return
        if self.video_dialog is not None and self.video_dialog.winfo_exists():
            message = ("目前的影片分析視窗已開啟。" if self.video_dialog.exercise == exercise
                       else "請先關閉目前的影片分析，再切換動作。")
            self.feedback.set(message)
            self.video_dialog.lift()
            return
        from .video_view import VideoDialog
        self.video_dialog = VideoDialog(self.root, self.accept_video, exercise=exercise)
        self._dialogs.add(self.video_dialog)
        return self.video_dialog

    def open_live(self, *, exercise="knee_extension", started_at=None):
        if self.busy:
            self.feedback.set("紀錄正在讀寫，請完成後再開啟即時鏡頭。")
            return
        if self.video_dialog is not None and self.video_dialog.winfo_exists():
            self.feedback.set("請先關閉影片分析，再開啟即時鏡頭。")
            self.video_dialog.lift()
            return
        if self.live_dialog is not None and self.live_dialog.winfo_exists():
            message = ("目前的即時鏡頭視窗已開啟。" if self.live_dialog.exercise == exercise
                       else "請先關閉目前的即時鏡頭，再切換動作。")
            self.feedback.set(message)
            self.live_dialog.lift()
            return
        from .live_view import LiveDialog
        save_dir = self.store.sessions_dir if self.store is not None else None
        self.live_dialog = LiveDialog(self.root, self.accept_live, can_start=lambda: not self.busy,
                                      exercise=exercise, save_video_dir=save_dir, started_at=started_at)
        self._dialogs.add(self.live_dialog)
        return self.live_dialog

    def _can_review_record(self, record_id):
        cached = self.session_analyses.get(record_id)
        if cached is not None and cached.trace and cached.video_path and Path(cached.video_path).is_file():
            return True
        if self.store is not None:
            return self.store.has_session_review(record_id)
        return False

    def review_selected(self):
        selected = self.table.selection()
        if not selected:
            return
        record = self.visible[int(selected[0])]
        record_id = record["record_id"]
        analysis = self.session_analyses.get(record_id)
        video_path = None
        if analysis is not None and analysis.trace and analysis.video_path and Path(analysis.video_path).is_file():
            video_path = analysis.video_path
        elif self.store is not None:
            try:
                analysis, resolved_video = self.store.load_session_review(record_id)
                video_path = str(resolved_video)
            except (OSError, ValueError) as error:
                self.feedback.set(f"無法開啟同步回看：{error}")
                self.feedback_label.configure(foreground="#b32d2e")
                return
        else:
            self.feedback.set("此筆紀錄沒有對應的影片與逐格證據，無法同步回看。")
            return
        from .review import ReviewWindow
        window = ReviewWindow(self.root, analysis=analysis, video_path=video_path)
        self.review_windows.append(window)
        self._dialogs.add(window)

    def _accept_analysis(self, result, source_label, prefix):
        record = result.record
        if result.trace and result.video_path:
            self.session_analyses[record["record_id"]] = result
        if self.store is not None:
            try:
                stored = self.store.append(record)
                if result.trace and result.video_path:
                    self.store.save_session_evidence(result)
            except (OSError, ValueError) as error:
                self.set_records([*self.records, record], source_label, from_store=False)
                self.has_unsaved_model_records = True
                self.table.selection_set(str(len(self.visible) - 1))
                self.table.see(str(len(self.visible) - 1))
                self.show_selection()
                self.feedback.set(f"{prefix}已加入清單，但自動保存至本機庫失敗：{error}；請改用匯出 JSON。")
                self.feedback_label.configure(foreground="#b32d2e")
                return
            self.viewing_store = True
            self.set_records(stored, str(self.store.records_path), mark_saved=True, from_store=True)
            self.table.selection_set(str(len(self.visible) - 1))
            self.table.see(str(len(self.visible) - 1))
            self.show_selection()
            suffix = "（含同步回看影片與逐格證據）" if (result.trace and result.video_path) else ""
            self.feedback.set(f"{prefix}已自動保存至本機紀錄庫（共 {len(stored)} 筆）{suffix}。")
            self.feedback_label.configure(foreground="#116d78")
            return
        self.set_records([*self.records, record], source_label, from_store=False)
        self.has_unsaved_model_records = True
        self.table.selection_set(str(len(self.visible) - 1))
        self.table.see(str(len(self.visible) - 1))
        self.show_selection()
        self.feedback.set(f"{prefix}已加入清單；請核對結果，再匯出 JSON 保存。")

    def accept_live(self, result):
        label = EXERCISE_NAMES.get(result.record['exercise'], "即時")
        self._accept_analysis(result, result.metadata['source_label'], f"即時{label}分析")

    def accept_video(self, result):
        self._accept_analysis(result, result.metadata['video_filename'], "影片分析")

    def load_demo(self):
        if not self._confirm_replace_unsaved():
            return
        self.load_path(EXAMPLES / DEMOS[self.demo.get()])

    def open_file(self):
        if not self._confirm_replace_unsaved():
            return
        path = filedialog.askopenfilename(parent=self.root, title="開啟復健紀錄", filetypes=[("JSON 紀錄", "*.json")])
        if path:
            self.load_path(path)

    def set_records(self, records, source, *, mark_saved=False, from_store=False):
        validate_records(records)
        self.records = deepcopy(records)
        self.viewing_store = from_store
        if mark_saved:
            self.has_unsaved_model_records = False
        kinds = {r["source"]["kind"] for r in records}
        if from_store:
            label = f"本機紀錄庫（自動保存，共 {len(records)} 筆）"
        else:
            label = "合成示範資料，非真實辨識結果" if kinds == {"synthetic"} else "含模型來源紀錄，來源真實性須另外核對"
            if not records:
                label = "空白紀錄檔"
        self.source.set(f"{label} ｜ {Path(source).name}")
        options = {
            "subject": sorted({r["subject_id"] for r in records}),
            "date": sorted({r["started_at"][:10] for r in records}),
            "exercise": [EXERCISE_NAMES[key] for key in EXERCISE_NAMES if any(r["exercise"] == key for r in records)],
            "side": [SIDE_NAMES[key] for key in ("left", "right") if any(key in r["sides"] for r in records)],
        }
        for key, values in options.items():
            self.boxes[key].configure(values=[ALL, *values])
        self.reset_filters()
        if self.on_records_changed is not None:
            self.on_records_changed(self.records)
        self.feedback.set(f"已載入 {len(records)} 筆紀錄，格式驗證通過。")
        self.feedback_label.configure(foreground="#116d78")

    def focus_record(self, record_id):
        """Select a specific record by ID in the table, clearing filters if needed."""
        for index, record in enumerate(self.visible):
            if record["record_id"] == record_id:
                self.table.selection_set(str(index))
                self.table.see(str(index))
                self.show_selection()
                return True
        self.reset_filters()
        for index, record in enumerate(self.visible):
            if record["record_id"] == record_id:
                self.table.selection_set(str(index))
                self.table.see(str(index))
                self.show_selection()
                return True
        return False

    def reset_filters(self):
        for variable in self.filters.values():
            variable.set(ALL)
        self.apply_filters()

    def apply_filters(self):
        values = {key: variable.get() for key, variable in self.filters.items()}
        self.visible = [record for record in self.records
                        if (values["subject"] in (ALL, record["subject_id"]))
                        and (values["date"] in (ALL, record["started_at"][:10]))
                        and (values["exercise"] in (ALL, EXERCISE_NAMES[record["exercise"]]))
                        and (values["side"] == ALL or any(SIDE_NAMES[s] == values["side"] for s in record["sides"]))]
        self.table.delete(*self.table.get_children())
        for index, record in enumerate(self.visible):
            complete = "／".join(str(s["confirmed_complete"]) for s in record["summaries"]) if record["summaries"] is not None else "—"
            gaps = sum(e["kind"] == "gap" for e in record["events"]) if record["summaries"] is not None else "—"
            self.table.insert("", "end", iid=str(index), values=(record["started_at"].replace("T", " "),
                              EXERCISE_NAMES[record["exercise"]], "／".join(SIDE_NAMES[s] for s in record["sides"]),
                              STATUS_NAMES[record["status"]], complete, gaps))
        self.match_label.set(f"符合 {len(self.visible)} 筆／共 {len(self.records)} 筆；雙側完整數依側別欄順序顯示。")
        self.export_button.configure(state="normal" if self.visible and not self.busy else "disabled")
        if self.visible:
            self.table.selection_set("0")
        self.show_selection()

    def show_selection(self, event=None):
        selected = self.table.selection()
        record = self.visible[int(selected[0])] if selected else None
        for variable in self.metrics.values():
            variable.set("—")
        self.notice.set("")
        self.selected_title.set("沒有符合條件的紀錄" if self.records else "請載入範例或 JSON 紀錄")
        self.review_button.configure(state="disabled")
        text = "調整查詢條件，或開啟其他紀錄檔。"
        if record:
            if self._can_review_record(record["record_id"]):
                self.review_button.configure(state="normal")
            self.selected_title.set(f"{EXERCISE_NAMES[record['exercise']]} ｜ {STATUS_NAMES[record['status']]} ｜ {record['subject_id']}")
            summaries = record["summaries"]
            if summaries is not None:
                summaries = [s for s in summaries if self.filters["side"].get() in (ALL, SIDE_NAMES[s["side"]])]
                for key, variable in self.metrics.items():
                    if key == "rom_deg":
                        variable.set("／".join((("左 " if s["side"] == "left" else "右 ") if len(summaries) > 1 else "") + display_rom(s) for s in summaries))
                    else:
                        variable.set("／".join((("左 " if s["side"] == "left" else "右 ") if len(summaries) > 1 else "") + display_count(s[key]) for s in summaries))
                if any(s["actual_complete_total"] is None for s in summaries):
                    self.notice.set("有無法判定片段；實際完整總數未知，不能據此認定次數減少。")
            else:
                self.notice.set("本筆沒有有效小結；「—」表示未提供結果，不代表正常零次。")
            lines = [f"紀錄：{record['record_id']}　場次：{record['session_id']}　契約：{record['schema_version']}",
                     f"開始：{record['started_at']}　片長：{record['duration_ms'] / 1000:g} 秒"]
            if summaries is not None:
                rom_parts = []
                for s in summaries:
                    if s.get("rom_deg") is not None:
                        rom_parts.append(f"{SIDE_NAMES[s['side']]} 最小 {s['min_angle_deg']:.1f}°–最大 {s['max_angle_deg']:.1f}°（ROM {s['rom_deg']:.1f}°）")
                if rom_parts:
                    lines.append("角度摘要：" + " ｜ ".join(rom_parts))
            lines.append(f"來源：{record['source']['reference']}")
            if record["error"]:
                lines.append(f"處理錯誤：{record['error']['code']} — {record['error']['message']}")
            for index, item in enumerate(record["events"], 1):
                kind = {"complete": "完整完成", "partial": "部分完成", "gap": "無法判定"}[item["kind"]]
                lines.append(f"{index}. {item['start_ms']/1000:g}–{item['end_ms']/1000:g} 秒　{SIDE_NAMES[item['side']]}　{kind}　{REASON_NAMES.get(item['reason'], '')}")
            if not record["events"]:
                lines.append("沒有已結算事件。")
            text = "\n".join(lines)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def save_file(self):
        if not self.visible or self.busy:
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="匯出目前清單（整檔替換）", defaultextension=".json", filetypes=[("JSON 紀錄", "*.json")], initialfile="復健紀錄.json")
        if path:
            snapshot = deepcopy(self.visible)
            def exported(_):
                self.has_unsaved_model_records = False
                self.feedback.set(f"已匯出 {len(snapshot)} 筆至 {path}；可用「開啟 JSON」重新讀取。")
            self.task(lambda: export_records(snapshot, path), exported, "正在驗證並匯出…")


def launch(path=None, *, initial_session=None, analysis_mode=None):
    from .mvp import RehabMVP
    root = tk.Tk()
    app = RehabMVP(root, path, store=RecordStore(),
                   initial_session=initial_session, analysis_mode=analysis_mode)
    root.mainloop()
