"""Synchronize a decoded source frame with saved angles and settled events."""

from bisect import bisect_left
import json
import math
from pathlib import Path
import queue
import re
import threading
import tkinter as tk
from tkinter import ttk

from . import validate_record
from .gui import EXERCISE_NAMES, REASON_NAMES, SIDE_NAMES, format_trunk_angle, release_tk_vars
from .video import VideoAnalysis, draw_trace_overlay, file_sha256
from .pose_overlay import POSE_LEGEND, POSE_POINT_COUNT


def validate_analysis(analysis):
    validate_record(analysis.record)
    metadata, trace = analysis.metadata, analysis.trace
    if not isinstance(metadata, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(metadata.get('video_sha256',''))):
        raise ValueError("分析證據缺少有效影片 SHA-256")
    if not isinstance(trace, list) or not trace or type(metadata.get('decoded_frames')) is not int or metadata['decoded_frames'] != len(trace):
        raise ValueError("逐格資料必須非空，且筆數須等於解碼影格數")
    lower, upper = (-90, 90) if analysis.record["exercise"] == "trunk_side_bend" else (0, 180)
    previous=-1
    for index,item in enumerate(trace):
        if not isinstance(item,dict):
            raise ValueError(f"trace[{index}] 必須為物件")
        if not {'time_ms','angle_deg','phase'} <= item.keys():
            raise ValueError(f"trace[{index}] 缺少時間、角度或階段欄位")
        timestamp=item.get('time_ms')
        angle=item.get('angle_deg')
        if type(timestamp) is not int or not previous < timestamp < analysis.record['duration_ms']:
            raise ValueError(f"trace[{index}] 時間須遞增且位於片長內")
        if angle is not None and (type(angle) not in (int,float) or not math.isfinite(angle) or not lower <= angle <= upper):
            raise ValueError(f"trace[{index}] 角度無效")
        if not isinstance(item.get('phase'),str):
            raise ValueError(f"trace[{index}] 缺少階段文字")
        for field in ('points', 'pose_points'):
            pts = item.get(field)
            if pts is None:
                continue
            if not isinstance(pts, list) or not (
                len(pts) == POSE_POINT_COUNT if field == 'pose_points' else 1 <= len(pts) <= 6
            ):
                raise ValueError(f"trace[{index}] {field} 格式無效")
            for entry in pts:
                if entry is not None and (
                    not isinstance(entry, (list, tuple)) or len(entry) != 2
                    or not all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in entry)
                ):
                    raise ValueError(f"trace[{index}] {field} 座標無效")
        previous=timestamp


def load_evidence(path):
    def invalid(value):
        raise ValueError(f"證據 JSON 不接受 {value}")
    with Path(path).open(encoding='utf-8-sig') as stream:
        value=json.load(stream,parse_constant=invalid)
    if not isinstance(value,dict) or not {'record','metadata','trace'} <= value.keys():
        raise ValueError("請選分析證據 JSON；紀錄清單沒有逐格資料，無法同步回看")
    analysis=VideoAnalysis(value['record'],value['metadata'],value['trace'])
    validate_analysis(analysis)
    return analysis


def frame_at_time(trace, time_ms):
    index=bisect_left([item['time_ms'] for item in trace],time_ms)
    return min(index,len(trace)-1)


def counts_at_time(record,time_ms, *, side=None):
    events = [event for event in record['events']
              if event['end_ms'] <= time_ms and (side is None or event['side'] in (side, "unknown"))]
    return {kind:sum(event['kind']==kind for event in events)
            for kind in ('complete','partial','gap')}


class ReviewDecoder:
    """One worker owns VideoCapture. Seeking replaces pending requests."""
    def __init__(self,analysis,path):
        self.analysis=analysis
        self.path=Path(path)
        self.requests=queue.Queue(maxsize=1)
        self.results=queue.Queue(maxsize=2)
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def emit(self,item):
        while not self.stop.is_set():
            try:
                self.results.put(item,timeout=.1)
                return
            except queue.Full:
                pass

    def request(self,sequence,index,show_overlay=True):
        try:self.requests.get_nowait()
        except queue.Empty:pass
        try:self.requests.put_nowait((sequence,index,bool(show_overlay)))
        except queue.Full:pass

    def run(self):
        capture=None
        try:
            validate_analysis(self.analysis)
            if not self.path.is_file():raise ValueError("找不到原影片，請重新選擇")
            if file_sha256(self.path,self.stop)!=self.analysis.metadata['video_sha256']:
                raise ValueError("影片與分析證據的 SHA-256 不符；請選分析時的原檔，勿選剪輯或轉檔版本")
            import cv2
            capture=cv2.VideoCapture(str(self.path))
            if not capture.isOpened():raise ValueError("無法開啟原影片")
            self.emit(('ready',None))
            next_index=-1
            exercise = self.analysis.record['exercise']
            sides = self.analysis.record['sides']
            side = sides[0] if len(sides) == 1 else None
            while not self.stop.is_set():
                try:sequence,index,show_overlay=self.requests.get(timeout=.1)
                except queue.Empty:continue
                if not 0 <= index < len(self.analysis.trace):raise ValueError("回看影格超出範圍")
                if next_index!=index:
                    if not capture.set(cv2.CAP_PROP_POS_FRAMES,index):
                        raise ValueError("此影片解碼器不支援逐格定位")
                ok,frame=capture.read()
                if not ok:raise ValueError(f"無法解碼第 {index+1} 格")
                position=capture.get(cv2.CAP_PROP_POS_FRAMES)
                if math.isfinite(position) and position>0 and abs(position-(index+1))>.5:
                    raise ValueError("解碼器未定位至指定影格，無法保證同步")
                next_index=index+1
                h,w=frame.shape[:2]
                scale=min(720/w,240/h,1)
                frame=cv2.resize(frame,(max(1,round(w*scale)),max(1,round(h*scale))))
                if show_overlay:
                    draw_trace_overlay(cv2, frame, self.analysis.trace[index], exercise, side=side)
                png=cv2.imencode('.png',frame)[1].tobytes()
                self.emit(('frame',(sequence,index,png)))
        except Exception as error:
            self.emit(('error',str(error)))
        finally:
            if capture is not None:capture.release()


class ReviewWindow(tk.Toplevel):
    def __init__(self,parent,analysis=None,video_path=None,report_path=None):
        super().__init__(parent)
        self.title("影片／角度／事件同步回看")
        self.geometry(f"980x{min(790,self.winfo_screenheight()-100)}")
        self.minsize(800,650)
        self.analysis=None
        self.decoder=None
        self.loading=queue.Queue()
        self.sequence=0
        self.index=0
        self.ready=False
        self.playing=False
        self.play_id=None
        self.photo=None
        self.updating=False
        body=ttk.Frame(self,padding=10)
        body.pack(fill='both',expand=True)
        ttk.Label(body,text="影片與判讀同步回看",font=('Microsoft JhengHei UI',17,'bold')).pack(anchor='w')
        self.info=tk.StringVar(value="正在載入並核對影片…")
        ttk.Label(body,textvariable=self.info,wraplength=930).pack(anchor='w',pady=4)
        self.preview=ttk.Label(body,anchor='center',text="載入中（回看不播放音訊）")
        self.preview.pack(fill='both',expand=True)
        ttk.Label(body, text=POSE_LEGEND, anchor='center').pack(fill='x')
        controls=ttk.Frame(body)
        controls.pack(fill='x',pady=4)
        self.play_button=ttk.Button(controls,text='播放',command=self.toggle,state='disabled')
        self.play_button.pack(side='left')
        self.back=ttk.Button(controls,text='上一格',command=lambda:self.step(-1),state='disabled')
        self.back.pack(side='left',padx=5)
        self.forward=ttk.Button(controls,text='下一格',command=lambda:self.step(1),state='disabled')
        self.forward.pack(side='left')
        self.speed=tk.StringVar(value='1')
        ttk.Label(controls,text=' 目標速度 ').pack(side='left')
        ttk.Combobox(controls,textvariable=self.speed,values=['0.5','1','2'],state='readonly',width=5).pack(side='left')
        self.show_overlay=tk.BooleanVar(value=True)
        self.overlay_button=ttk.Checkbutton(controls,text='顯示姿態標註',variable=self.show_overlay,
                                            command=lambda:self.request(self.index))
        self.overlay_button.pack(side='left',padx=(10,0))
        self.clock=tk.StringVar(value='—')
        ttk.Label(controls,textvariable=self.clock).pack(side='right')
        self.scale=ttk.Scale(body,from_=0,to=1,command=self.seek_slider,state='disabled')
        self.scale.pack(fill='x')
        self.position=tk.StringVar(value='')
        ttk.Label(body,textvariable=self.position,wraplength=930).pack(anchor='w',pady=4)
        self.chart=tk.Canvas(body,height=110,background='white',highlightthickness=1,highlightbackground='#ccd6df')
        self.chart.pack(fill='x')
        self.chart.bind('<Configure>',lambda event:self.draw_chart())
        self.chart.bind('<Button-1>',self.seek_chart)
        self.chart_note = tk.StringVar(value="角度曲線為抽樣顯示。橘色為部分、紅色為缺漏、綠色為完整。點圖或事件可定位。")
        ttk.Label(body,textvariable=self.chart_note,wraplength=760).pack(anchor='w',pady=3)
        columns=('kind','start','end')
        self.events=ttk.Treeview(body,columns=columns,show='headings',height=3,selectmode='browse')
        for key,label in zip(columns,('事件（結束時才結算）','起始秒','結束秒')):
            self.events.heading(key,text=label)
            self.events.column(key,width=180)
        self.events.pack(fill='x')
        self.events.bind('<<TreeviewSelect>>',self.seek_event)
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.bind('<Left>',lambda event:self.step(-1))
        self.bind('<Right>',lambda event:self.step(1))
        self.bind('<space>',lambda event:self.toggle())
        def load():
            try:
                loaded=load_evidence(report_path) if report_path is not None else analysis
                if loaded is None:raise ValueError('缺少分析證據')
                validate_analysis(loaded)
                path=video_path or loaded.video_path
                if not path:raise ValueError('請選擇原影片')
                self.loading.put((loaded,path,None))
            except Exception as error:self.loading.put((None,None,str(error)))
        threading.Thread(target=load,daemon=True).start()
        self.poll_id=self.after(40,self.poll)

    def poll(self):
        try:analysis,path,error=self.loading.get_nowait()
        except queue.Empty:pass
        else:
            if error:self.info.set(f'無法回看：{error}')
            else:
                self.analysis=analysis
                self.scale.configure(to=len(analysis.trace)-1)
                self.decoder=ReviewDecoder(analysis,path)
                trunk = analysis.record['exercise'] == 'trunk_side_bend'
                if trunk:
                    self.chart_note.set(self.chart_note.get() + " 正值為本人左側，負值為本人右側。")
                for i,e in enumerate(analysis.record['events']):
                    title = self.kind_name(e['kind'])
                    if trunk:
                        title = f"{SIDE_NAMES[e['side']]} {title}"
                    self.events.insert('', 'end',iid=str(i),values=(title,e['start_ms']/1000,e['end_ms']/1000))
                self.draw_chart()
        if self.decoder is not None:
            try:kind,value=self.decoder.results.get_nowait()
            except queue.Empty:pass
            else:
                if kind=='ready':
                    self.ready=True
                    for widget in (self.play_button,self.back,self.forward,self.scale):widget.configure(state='normal')
                    version=self.analysis.metadata.get('counter_version','舊版未標記')
                    exercise = EXERCISE_NAMES[self.analysis.record['exercise']]
                    self.info.set(f"{self.analysis.metadata.get('video_filename','原影片')} ｜ {exercise} ｜ 影片雜湊符合 ｜ 計次版本 {version}")
                    if any('pose_points' not in item and 'points' not in item for item in self.analysis.trace):
                        self.info.set(self.info.get() + "\n部分影格未保存姿態點，僅顯示可用標註。")
                    self.request(0)
                elif kind=='error':
                    self.pause()
                    self.ready=False
                    for widget in (self.play_button,self.back,self.forward,self.scale):widget.configure(state='disabled')
                    self.info.set(f'無法回看：{value}')
                else:
                    sequence,index,png=value
                    if sequence==self.sequence:
                        self.render(index,png)
        self.poll_id=self.after(30,self.poll)

    @staticmethod
    def kind_name(kind):
        return {'complete':'完整','partial':'部分','gap':'無法判定'}[kind]

    def request(self,index):
        if not self.ready:return
        self.sequence+=1
        self.decoder.request(self.sequence,max(0,min(int(index),len(self.analysis.trace)-1)),self.show_overlay.get())

    def render(self,index,png):
        self.index=index
        self.photo=tk.PhotoImage(data=png)
        self.preview.configure(image=self.photo,text='')
        self.updating=True
        self.scale.set(index)
        self.updating=False
        item=self.analysis.trace[index]
        time_ms=item['time_ms']
        self.clock.set(f"{time_ms/1000:.3f} 秒 ｜ 第 {index+1}/{len(self.analysis.trace)} 格")
        record = self.analysis.record
        exercise = record['exercise']
        trunk = exercise == "trunk_side_bend"
        angle='未知' if item['angle_deg'] is None else f"{item['angle_deg']:.1f}°"
        angle_label = {"knee_extension": "膝角", "elbow_flexion_extension": "肘角", "trunk_side_bend": "側彎角"}[exercise]
        if trunk:
            angle = format_trunk_angle(item['angle_deg'])
        reason = item.get('reason')
        if item['angle_deg'] is None and isinstance(reason, str) and reason in REASON_NAMES:
            angle += f"（{REASON_NAMES[reason]}）"
        active = "無事件"
        for event in record['events']:
            if event['start_ms'] <= time_ms < event['end_ms']:
                active = self.kind_name(event['kind'])
                if trunk:
                    active = f"{SIDE_NAMES[event['side']]} {active}"
                break
        labels = []
        for side in record['sides'] if trunk else (None,):
            counts = counts_at_time(record, time_ms, side=side)
            side_label = f"{SIDE_NAMES[side]} " if side is not None else ""
            labels.append(f"{side_label}完整 {counts['complete']}、部分 {counts['partial']}、缺漏 {counts['gap']}")
        self.position.set(f"{angle_label} {angle} ｜ {item['phase']} ｜ 目前區段：{active}\n"
                          f"截至此時已結算：{' ｜ '.join(labels)}（影片最後一格之後結束的事件，須以總結果為準）")
        self.draw_chart()
        if self.playing:
            if index+1==len(self.analysis.trace):self.pause()
            else:
                delay=max(1,round((self.analysis.trace[index+1]['time_ms']-time_ms)/float(self.speed.get())))
                self.play_id=self.after(delay,lambda:self.request(index+1))

    def pause(self):
        self.playing=False
        self.play_button.configure(text='播放')
        if self.play_id is not None:
            self.after_cancel(self.play_id)
            self.play_id=None

    def toggle(self):
        if not self.ready:return
        if self.playing:self.pause()
        else:
            self.playing=True
            self.play_button.configure(text='暫停')
            self.request(0 if self.index==len(self.analysis.trace)-1 else self.index)

    def step(self,direction):
        self.pause()
        self.request(self.index+direction)

    def seek_slider(self,value):
        if self.updating or not self.ready:return
        self.pause()
        self.request(round(float(value)))

    def seek_chart(self,event):
        if not self.ready:return
        duration=self.analysis.record['duration_ms']
        time_ms=max(0,min(duration,(event.x-35)/max(1,self.chart.winfo_width()-45)*duration))
        self.pause()
        self.request(frame_at_time(self.analysis.trace,time_ms))

    def seek_event(self,event=None):
        selected=self.events.selection()
        if not selected or not self.ready:return
        self.pause()
        self.request(frame_at_time(self.analysis.trace,self.analysis.record['events'][int(selected[0])]['start_ms']))

    def draw_chart(self):
        if self.analysis is None:return
        canvas=self.chart
        canvas.delete('all')
        width=max(50,canvas.winfo_width())
        duration=self.analysis.record['duration_ms']
        trace=self.analysis.trace
        trunk = self.analysis.record['exercise'] == 'trunk_side_bend'
        if trunk:
            peak = max((abs(item['angle_deg']) for item in trace if item['angle_deg'] is not None), default=0)
            limit = max(30, math.ceil(peak / 15) * 15)
            ticks = (-limit, 0, limit)
        else:
            ticks = (0, 90, 180)
        lower, upper = ticks[0], ticks[-1]
        x=lambda time_ms:35+(width-45)*time_ms/max(1,duration)
        y=lambda angle:100-90*(angle-lower)/(upper-lower)
        for e in self.analysis.record['events']:
            color={'complete':'#dcefe4','partial':'#ffe8c6','gap':'#ffdcdc'}[e['kind']]
            canvas.create_rectangle(x(e['start_ms']),8,x(e['end_ms']),101,fill=color,outline='')
        for angle in ticks:
            label = f"{angle:+d}" if trunk and angle else str(angle)
            canvas.create_text(19,y(angle),text=label,fill='#687786')
            canvas.create_line(35,y(angle),width-10,y(angle),fill='#e0e5e9')
        stride=max(1,len(trace)//700)
        points=[]
        for i,item in enumerate(trace):
            if item['angle_deg'] is None:
                if len(points)>2:canvas.create_line(*points,fill='#176d83',width=2)
                points=[]
            elif i%stride==0 or i==len(trace)-1:
                points.extend((x(item['time_ms']),y(item['angle_deg'])))
        if len(points)>2:canvas.create_line(*points,fill='#176d83',width=2)
        canvas.create_line(x(trace[self.index]['time_ms']),4,x(trace[self.index]['time_ms']),104,fill='#182c3d',width=2)

    def close(self):
        self.pause()
        if self.decoder is not None:self.decoder.stop.set()
        self.after_cancel(self.poll_id)
        self.destroy()
        release_tk_vars(self)


def launch_review(record_id, *, store_dir=None):
    """Open the synchronized review window for one saved session in RecordStore."""
    from .store import RecordStore

    store = RecordStore(store_dir) if store_dir is not None else RecordStore()
    analysis, video_path = store.load_session_review(record_id)
    root = tk.Tk()
    root.withdraw()
    window = ReviewWindow(root, analysis=analysis, video_path=str(video_path))

    def close_all():
        if window.winfo_exists():
            window.close()
        if root.winfo_exists():
            root.destroy()

    window.protocol("WM_DELETE_WINDOW", close_all)
    root.mainloop()
