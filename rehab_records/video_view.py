"""Video analysis dialog with a bounded preview queue and cooperative cancellation."""

from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .knee import KneeSettings
from .video import AnalysisCancelled, analyse_video, save_evidence


class VideoDialog(tk.Toplevel):
    def __init__(self, parent, on_result):
        super().__init__(parent)
        self.title("伸膝影片分析｜試驗版")
        self.geometry("820x740")
        self.minsize(740, 650)
        self.on_result = on_result
        self.running = False
        self.analysis = None
        self.cancel_event = threading.Event()
        self.previews = queue.Queue(maxsize=1)
        self.completed = queue.Queue()
        self.saved = queue.Queue()
        self.saving = False
        self.photo = None
        self.review_windows = []
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="伸膝影片分析", font=("Microsoft JhengHei UI", 18, "bold")).pack(anchor="w")
        ttk.Label(body, text="單人、活動側側拍，髖／膝／踝全程入鏡。參數為試驗值，須人工核對。", wraplength=760).pack(anchor="w", pady=(3,8))
        row = ttk.Frame(body)
        row.pack(fill="x")
        self.path = tk.StringVar()
        ttk.Entry(row, textvariable=self.path).pack(side="left", fill="x", expand=True)
        self.browse = ttk.Button(row, text="選擇影片…", command=self.choose)
        self.browse.pack(side="right", padx=(6,0))
        fields = ttk.Frame(body)
        fields.pack(fill="x", pady=8)
        self.values = {}
        self.inputs = []
        entries = (("subject", "個案代碼", "test-person-001"),
                   ("side", "本人側別", "本人右側"),
                   ("start_angle", "起始角上限（度）", "100"),
                   ("target_angle", "伸直目標角（度）", "155"),
                   ("excursion", "啟動幅度（度）", "15"),
                   ("visibility", "可見度下限", "0.65"),
                   ("settle_ms", "階段穩定時間（毫秒）", "120"),
                   ("started_at", "紀錄時間（預設分析時間）", datetime.now().astimezone().isoformat(timespec="seconds")))
        for index, (key,label,default) in enumerate(entries):
            r,c=divmod(index,4)
            fields.columnconfigure(c,weight=1)
            ttk.Label(fields,text=label).grid(row=r*2,column=c,sticky="w",pady=(3,0))
            variable=tk.StringVar(value=default)
            widget=ttk.Combobox(fields,textvariable=variable,values=["本人左側","本人右側"],state="readonly",width=20) if key=="side" else ttk.Entry(fields,textvariable=variable,width=20)
            widget.grid(row=r*2+1,column=c,sticky="ew",padx=(0,8))
            self.values[key]=variable
            self.inputs.append(widget)
        self.confirmed=tk.BooleanVar(value=False)
        self.confirm_button=ttk.Checkbutton(body,text="已確認影片為單人坐姿伸膝側拍，並選好本人活動側",variable=self.confirmed)
        self.confirm_button.pack(anchor="w")
        self.preview=ttk.Label(body,text="分析時顯示影片與髖－膝－踝連線",anchor="center")
        self.preview.pack(fill="both",expand=True,pady=8)
        self.progress=ttk.Progressbar(body,mode="determinate")
        self.progress.pack(fill="x")
        self.message=tk.StringVar(value="選擇本機影片後按開始；不會啟用即時鏡頭。")
        ttk.Label(body,textvariable=self.message,wraplength=780).pack(anchor="w",pady=6)
        actions=ttk.Frame(body)
        actions.pack(fill="x")
        self.start_button=ttk.Button(actions,text="開始分析",command=self.start)
        self.start_button.pack(side="left")
        self.cancel_button=ttk.Button(actions,text="取消分析",command=self.cancel,state="disabled")
        self.cancel_button.pack(side="left",padx=6)
        self.review_button=ttk.Button(actions,text="同步回看",command=self.review,state="disabled")
        self.review_button.pack(side="left",padx=3)
        self.report_button=ttk.Button(actions,text="開啟證據回看…",command=self.open_report)
        self.report_button.pack(side="left",padx=3)
        self.evidence_button=ttk.Button(actions,text="儲存分析證據…",command=self.save_evidence,state="disabled")
        self.evidence_button.pack(side="right")
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.poll_id=self.after(60,self.poll)

    def choose(self):
        path=filedialog.askopenfilename(parent=self,title="選擇坐姿伸膝影片",filetypes=[("影片","*.mp4 *.avi *.mov *.mkv *.m4v"),("所有檔案","*.*")])
        if path:
            self.path.set(path)

    def start(self):
        if self.running or self.saving:
            return
        try:
            if not self.confirmed.get():
                raise ValueError("請先核對側拍坐姿與本人活動側，勾選確認")
            settings=KneeSettings(**{key:(int(self.values[key].get()) if key=="settle_ms" else float(self.values[key].get()))
                                     for key in ("start_angle","target_angle","excursion","visibility","settle_ms")})
            settings.validate()
            path=self.path.get()
            if not Path(path).is_file():
                raise ValueError("請選擇存在的影片檔案")
            side="left" if self.values['side'].get()=="本人左側" else "right"
            subject=self.values['subject'].get()
            stamp=self.values['started_at'].get()
        except ValueError as error:
            self.message.set(f"無法開始：{error}")
            return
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
                result=analyse_video(path,side=side,subject_id=subject,settings=settings,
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
            self.photo=tk.PhotoImage(data=item['png'])
            self.preview.configure(image=self.photo,text="")
            self.progress.configure(value=100*item['frame']/item['total'] if item['total'] else 0)
            angle="未知" if item['angle'] is None else f"{item['angle']:.1f}°"
            self.message.set(f"{item['time_ms']/1000:.1f} 秒 ｜ 角度 {angle} ｜ {item['phase']}" if not self.cancel_event.is_set() else "正在取消…")
        try:
            result,error=self.completed.get_nowait()
        except queue.Empty:
            pass
        else:
            self.running=False
            if error is None and self.cancel_event.is_set():
                error=AnalysisCancelled("已取消分析，未加入中途結果，原紀錄保留")
            for widget in (*self.inputs,self.start_button,self.browse,self.confirm_button):
                widget.configure(state="readonly" if isinstance(widget,ttk.Combobox) else "normal")
            self.cancel_button.configure(state="disabled")
            if error is not None:
                self.message.set(str(error) if isinstance(error,AnalysisCancelled) else f"分析失敗：{error}；原紀錄保留。")
            else:
                self.analysis=result
                self.progress.configure(value=100)
                self.on_result(result)
                self.evidence_button.configure(state="normal")
                self.review_button.configure(state="normal")
                summary=result.record['summaries']
                self.message.set("分析完成，已加入主畫面。" +
                                 (f"完整 {summary[0]['confirmed_complete']}、部分 {summary[0]['partial']}、缺漏 {summary[0]['gap_segments']}；請人工比對。" if summary else "全程未偵測到人物，未產生正常零次小結。"))
        self.poll_id=self.after(60,self.poll)

    def save_evidence(self):
        if self.analysis is None or self.saving:
            return
        path=filedialog.asksaveasfilename(parent=self,title="儲存分析證據（含角度時間序列，不含影片）",defaultextension=".json",initialfile="伸膝分析證據.json",filetypes=[("JSON","*.json")])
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
        self.destroy()
