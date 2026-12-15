"""Tk live-preview dialog; all Tk state stays on the main thread."""

import tkinter as tk
import base64
import math
import queue
import struct
import threading
import zlib
from tkinter import ttk

from .camo_launcher import launch_camo
from .elbow import ElbowSettings
from .gui import SIDE_NAMES, format_trunk_angle, release_tk_vars
from .knee import KneeSettings
from .live import BACKENDS, CameraSession, LIVE_EXERCISES, validate_camera_input
from .pose_overlay import POSE_LEGEND
from .trunk import TrunkSettings

LIVE_SIDES = {"本人左側": "left", "本人右側": "right"}
REASONS = {"no_detection": "未偵測到人物", "keypoints_missing": "髖／膝／踝不完整或不可見",
           "unreadable_view": "畫面有多人，或腿部姿勢不適用坐姿伸膝判讀"}
EXERCISE_REASONS = {
    "knee_extension": REASONS,
    "elbow_flexion_extension": {
        "no_detection": "未偵測到人物",
        "keypoints_missing": "肩／肘／腕不完整或不可見",
        "unreadable_view": "畫面有多人，無法判讀單人屈伸肘",
    },
    "trunk_side_bend": {
        "no_detection": "未偵測到人物",
        "keypoints_missing": "雙肩或雙髖不完整或不可見",
        "unreadable_view": "畫面有多人或已轉離正面，無法判讀側彎",
    },
}


def rounded_image(window, fill, outline, radius=12, size=(48, 36)):
    """Create a transparent, antialiased surface for a stretchable ttk element."""
    width, height = size
    fill_rgb = bytes.fromhex(fill.lstrip("#"))
    line_rgb = bytes.fromhex(outline.lstrip("#"))
    pixels = bytearray()
    samples = 3

    def inside(x, y, inset):
        left, top, right, bottom = inset, inset, width - inset, height - inset
        if not (left <= x < right and top <= y < bottom):
            return False
        r = max(0, radius - inset)
        dx = max(left + r - x, 0, x - (right - r))
        dy = max(top + r - y, 0, y - (bottom - r))
        return dx * dx + dy * dy <= r * r

    for y in range(height):
        pixels.append(0)
        for x in range(width):
            colors = []
            for sy in range(samples):
                for sx in range(samples):
                    px, py = x + (sx + .5) / samples, y + (sy + .5) / samples
                    if inside(px, py, 0):
                        colors.append(fill_rgb if inside(px, py, 1) else line_rgb)
            if colors:
                pixels.extend(round(sum(c[channel] for c in colors) / len(colors)) for channel in range(3))
                pixels.append(round(255 * len(colors) / (samples * samples)))
            else:
                pixels.extend((0, 0, 0, 0))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(pixels))) + chunk(b"IEND", b""))
    return tk.PhotoImage(master=window, data=base64.b64encode(png))


def configure_rounded_live_elements(window, style):
    # ttk images use a fixed border so corners remain round as widgets resize.
    root = window._root()
    if hasattr(root, "_live_round_images"):
        return
    palette = {
        "cream": ("#FBF7EF", "#d7dfd2"),
        "active": ("#F1DDC6", "#d5b99c"),
        "pressed": ("#A8CDBB", "#79a48e"),
        "primary": ("#3C7D6B", "#3C7D6B"),
        "primary_active": ("#347765", "#347765"),
        "primary_pressed": ("#326958", "#326958"),
        "disabled": ("#e0e7df", "#d3ddd3"),
        "white": ("#ffffff", "#b8cdbf"),
        "preview": ("#29443C", "#29443C"),
    }
    images = {key: rounded_image(window, *colors) for key, colors in palette.items()}
    images["check_off"] = rounded_image(window, "#ffffff", "#79a48e", radius=7, size=(22, 22))
    images["check_on"] = rounded_image(window, "#3C7D6B", "#3C7D6B", radius=7, size=(22, 22))
    for x, y in ((5, 11), (6, 12), (7, 13), (8, 14), (9, 15),
                 (10, 14), (11, 13), (12, 12), (13, 11), (14, 10), (15, 9), (16, 8)):
        images["check_on"].put("#ffffff", to=(x, y, x + 2, y + 2))
    root._live_round_images = images
    style.element_create("LiveButton.surface", "image", images["cream"],
                         ("disabled", images["disabled"]), ("pressed", images["pressed"]),
                         ("active", images["active"]), border=12, sticky="nswe")
    style.element_create("LivePrimary.surface", "image", images["primary"],
                         ("disabled", images["disabled"]), ("pressed", images["primary_pressed"]),
                         ("active", images["primary_active"]), border=12, sticky="nswe")
    for name, color in (("LiveEntry.surface", "white"), ("LiveCard.surface", "cream"),
                        ("LivePreview.surface", "preview")):
        style.element_create(name, "image", images[color], border=12, sticky="nswe")
    style.element_create("LiveCheck.indicator", "image", images["check_off"],
                         ("selected", images["check_on"]))

    def button_layout(surface):
        return [(surface, {"sticky": "nswe", "children": [
            ("Button.focus", {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})
            ]})
        ]})]

    style.layout("Live.TButton", button_layout("LiveButton.surface"))
    style.layout("LivePrimary.TButton", button_layout("LivePrimary.surface"))
    style.layout("Live.TEntry", [("LiveEntry.surface", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})
    ]})])
    style.layout("Live.TCombobox", [("LiveEntry.surface", {"sticky": "nswe", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})
    ]})])
    for name, surface in (("LiveMetric.TLabel", "LiveCard.surface"), ("LivePreview.TLabel", "LivePreview.surface")):
        style.layout(name, [(surface, {"sticky": "nswe", "children": [
            ("Label.padding", {"sticky": "nswe", "children": [("Label.label", {"sticky": "nswe"})]})
        ]})])
    style.layout("Live.TLabelframe", [("LiveCard.surface", {"sticky": "nswe"})])
    style.layout("LiveField.TFrame", [("LiveCard.surface", {"sticky": "nswe"})])
    style.layout("Live.TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("LiveCheck.indicator", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
            ("Checkbutton.label", {"sticky": "nswe"})]})
    ]})])


def configure_live_styles(window):
    """Use the web dashboard palette in this dialog's ttk styles."""
    style = ttk.Style(window)
    background = "#E0EDE0"
    ink = "#29443C"
    green = "#3C7D6B"
    cream = "#FBF7EF"
    font = ("Microsoft JhengHei UI", 11)
    window.configure(background=background)
    style.configure("Live.TFrame", background=background)
    style.configure("Live.TLabel", background=background, foreground=ink, font=font)
    style.configure("LiveTitle.TLabel", background=background, foreground=ink,
                    font=("Microsoft JhengHei UI", 19, "bold"))
    style.configure("LiveHint.TLabel", background=background, foreground="#72523E", font=font)
    style.configure("LiveMetric.TLabel", background=background, foreground=ink,
                    font=("Microsoft JhengHei UI", 13, "bold"), padding=10)
    style.configure("LivePreview.TLabel", background=background, foreground=cream,
                    font=("Microsoft JhengHei UI", 13), padding=8)
    style.configure("LivePreview.TFrame", background="#29443C")
    style.configure("Live.TLabelframe", background=cream, bordercolor="#A8CDBB", relief="solid")
    style.configure("Live.TLabelframe.Label", background=cream, foreground=ink,
                    font=("Microsoft JhengHei UI", 11, "bold"))
    style.configure("LiveField.TLabel", background=cream, foreground=ink, font=font)
    style.configure("LiveField.TFrame", background=cream)
    style.configure("Live.TButton", background=cream, foreground=ink, padding=(12, 8), font=font)
    style.map("Live.TButton", background=[("disabled", "#e0e7df"), ("pressed", "#A8CDBB"),
                                        ("active", "#F1DDC6")],
              foreground=[("disabled", "#71857D"), ("!disabled", ink)])
    style.configure("LivePrimary.TButton", background=green, foreground="white",
                    padding=(14, 8), font=("Microsoft JhengHei UI", 11, "bold"))
    style.map("LivePrimary.TButton", background=[("disabled", "#e0e7df"), ("pressed", "#326958"),
                                                ("active", "#347765")],
              foreground=[("disabled", "#71857D"), ("!disabled", "white")])
    style.configure("Live.TEntry", fieldbackground="white", foreground=ink, padding=5, font=font)
    style.configure("Live.TCombobox", fieldbackground="white", background="#A8CDBB",
                    foreground=ink, padding=5, font=font)
    style.map("Live.TCombobox", fieldbackground=[("readonly", "white"), ("disabled", "#e0e7df")],
              foreground=[("readonly", ink)])
    style.configure("Live.TCheckbutton", background=background, foreground=ink, font=font, padding=4)
    style.map("Live.TCheckbutton", background=[("active", background)])
    configure_rounded_live_elements(window, style)


def apply_live_styles(widget):
    """Style the widgets in this dialog, including the collapsed settings frame."""
    styles = {"TFrame": "Live.TFrame", "TLabel": "Live.TLabel", "TButton": "Live.TButton",
              "TEntry": "Live.TEntry", "TCombobox": "Live.TCombobox",
              "TCheckbutton": "Live.TCheckbutton", "TLabelframe": "Live.TLabelframe"}
    for child in widget.winfo_children():
        if isinstance(child, (ttk.Frame, ttk.Label, ttk.Button, ttk.Entry, ttk.Combobox,
                              ttk.Checkbutton, ttk.LabelFrame)):
            child.configure(style=styles[child.winfo_class()])
        apply_live_styles(child)


class LiveDialog(tk.Toplevel):
    def __init__(self, parent, on_result, can_start=lambda: True, *, exercise="knee_extension", save_video_dir=None,
                 started_at=None):
        if exercise not in LIVE_EXERCISES:
            raise ValueError("此動作尚未支援即時鏡頭分析")
        descriptions = {
            "knee_extension": (
                "伸膝", "膝角", KneeSettings,
                "先在 Camo Studio 確認手機畫面，再以單人、活動側側拍（鏡頭約髖部高度），讓頭頂至雙腳與同側髖／膝／踝完整入鏡。",
                "已確認單人坐姿伸膝側拍，並核對本人活動側",
                "可見關鍵點可判讀，請人工核對側拍與動作",
            ),
            "elbow_flexion_extension": (
                "屈伸肘", "肘角", ElbowSettings,
                "先在 Camo Studio 確認手機畫面，再以單人、活動側側拍，讓同側肩／肘／腕全程完整入鏡。",
                "已確認單人坐姿屈伸肘側拍，並核對本人活動側",
                "可見關鍵點可判讀，請人工核對側拍與動作",
            ),
            "trunk_side_bend": (
                "軀幹側彎", "側彎角", TrunkSettings,
                "先在 Camo Studio 確認手機畫面，再以單人、坐姿正面拍攝，讓雙肩與雙髖全程完整入鏡並核對鏡像設定。",
                "已確認單人坐姿正面拍攝，雙肩與雙髖全程可見",
                "雙肩與雙髖可判讀，請人工核對正面取景與鏡像",
            ),
        }
        super().__init__(parent)
        self.exercise = exercise
        self.is_elbow = exercise == "elbow_flexion_extension"
        self.is_trunk = exercise == "trunk_side_bend"
        (self.exercise_label, self.angle_label, self.settings_type,
         guide_text, confirm_text, self.ok_hint) = descriptions[exercise]
        self.reasons = EXERCISE_REASONS[exercise]
        self.title(f"Camo 即時{self.exercise_label}｜試驗版")
        self.geometry(f"{min(1080, self.winfo_screenwidth()-60)}x{min(760, self.winfo_screenheight()-100)}")
        self.minsize(820, 620)
        self.on_result = on_result
        self.can_start = can_start
        self.save_video_dir = save_video_dir
        self.started_at = started_at
        self.running = False
        self.session = None
        self.analysis = None
        self.review_windows = []
        self.focus_region = None
        self.closing = False
        self.photo = None
        self._preview_png = None
        self._preview_resize_id = None
        self._preview_render_key = None
        self.launching = False
        self.launch_results = queue.Queue()
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        title_label = ttk.Label(body, text=f"Camo 即時姿態與{self.exercise_label}")
        title_label.pack(anchor="w")
        connection = ttk.Frame(body)
        connection.pack(fill='x', pady=(5, 0))
        self.camo_button = ttk.Button(connection, text='開啟 Camo Studio', command=self.open_camo)
        self.camo_button.pack(side='left')
        ttk.Label(connection, text='① 開啟 Camo → ② 手機連線並核對畫面 → ③ 開始即時分析').pack(side='left', padx=8)
        # The viewport gets the remaining space; image dimensions never request
        # more layout space or displace the persistent stop/cancel controls.
        workspace = ttk.Frame(body)
        workspace.pack(fill="both", expand=True, pady=(8, 0))
        workspace.columnconfigure(0, weight=1)
        workspace.rowconfigure(0, weight=1)
        self.preview_area = ttk.Frame(workspace, width=1, height=1)
        self.preview_area.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.preview = ttk.Label(self.preview_area, text="手機畫面與復健部位骨架將顯示於此", anchor="center", wraplength=300)
        self.preview.place(relwidth=1, relheight=1)
        self.preview.bind("<Configure>", self._queue_preview_resize)
        legend_label = ttk.Label(workspace, text=POSE_LEGEND, anchor="center", wraplength=500)
        legend_label.grid(row=1, column=0, sticky="ew", pady=(6, 0))

        settings_shell = ttk.Frame(workspace, width=310)
        settings_shell.grid(row=0, column=1, rowspan=2, sticky="ns")
        settings_shell.grid_propagate(False)
        settings_shell.rowconfigure(0, weight=1)
        settings_shell.columnconfigure(0, weight=1)
        self.settings_canvas = tk.Canvas(settings_shell, width=288, highlightthickness=0, background="#E0EDE0")
        self.settings_canvas.grid(row=0, column=0, sticky="nsew")
        settings_scroll = ttk.Scrollbar(settings_shell, orient="vertical", command=self.settings_canvas.yview)
        settings_scroll.grid(row=0, column=1, sticky="ns")
        self.settings_canvas.configure(yscrollcommand=settings_scroll.set)
        settings_panel = ttk.Frame(self.settings_canvas)
        settings_window = self.settings_canvas.create_window(0, 0, window=settings_panel, anchor="nw")
        settings_panel.bind("<Configure>", lambda _e: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox("all")))
        self.settings_canvas.bind("<Configure>", lambda e: self.settings_canvas.itemconfigure(settings_window, width=e.width))
        guide_label = ttk.Label(body, text=guide_text, wraplength=850)
        guide_label.pack(anchor="w", pady=5, before=workspace)
        body.bind("<Configure>", lambda e: guide_label.configure(wraplength=max(1, e.width-24)))
        self.values = {}
        self.inputs = []
        defaults = self.settings_type()

        basic_fields = ttk.Frame(settings_panel)
        basic_fields.pack(fill="x", pady=(2, 4))
        basic_entries = [("subject", "個案代碼", "test-person-001", None)]
        if not self.is_trunk:
            basic_entries.append((
                "side", "本人活動側（必選）" if self.is_elbow else "本人活動側",
                "" if self.is_elbow else "本人右側", list(LIVE_SIDES),
            ))
        for column, (key, label, default, choices) in enumerate(basic_entries):
            basic_fields.columnconfigure(0, weight=1)
            ttk.Label(basic_fields, text=label).grid(row=column*2, column=0, sticky="w")
            variable = tk.StringVar(value=default)
            widget = (ttk.Combobox(basic_fields, textvariable=variable, values=choices, state="readonly", width=20)
                      if choices else ttk.Entry(basic_fields, textvariable=variable, width=20))
            widget.grid(row=column*2+1, column=0, sticky="ew", pady=(2, 6))
            self.values[key] = variable
            self.inputs.append(widget)

        self.advanced_visible = False
        self.advanced_toggle = ttk.Button(settings_panel, text="▶ 進階設定", command=self.toggle_advanced)
        self.advanced_toggle.pack(anchor="w", pady=(2, 4))
        self.advanced_frame = ttk.LabelFrame(settings_panel, text="進階鏡頭與工程參數", padding=8)
        if self.is_trunk:
            adv_entries = (
                ("index", "鏡頭索引（本機 Camo 為 1）", "1", None),
                ("backend", "擷取後端", BACKENDS[0], BACKENDS),
                ("center_angle", "回正角度上限（度）", f"{defaults.center_angle:g}", None),
                ("left_target_angle", "本人左側目標（度）", f"{defaults.left_target_angle:g}", None),
                ("right_target_angle", "本人右側目標（度）", f"{defaults.right_target_angle:g}", None),
                ("excursion", "啟動幅度（度）", f"{defaults.excursion:g}", None),
                ("visibility", "可見度下限", f"{defaults.visibility:g}", None),
                ("hold_ms", "達標維持（毫秒）", str(defaults.hold_ms), None),
            )
            self.float_fields = ("center_angle", "left_target_angle", "right_target_angle", "excursion", "visibility")
        else:
            adv_entries = [
                ("index", "鏡頭索引（本機 Camo 為 1）", "1", None),
                ("backend", "擷取後端", BACKENDS[0], BACKENDS),
                ("start_angle", "起始肘角下限（度）" if self.is_elbow else "起始角上限（度）",
                 f"{defaults.start_angle:g}", None),
                ("target_angle", "彎肘目標角上限（度）" if self.is_elbow else "伸直目標角（度）",
                 f"{defaults.target_angle:g}", None),
                ("excursion", "啟動幅度（度）", f"{defaults.excursion:g}", None),
                ("visibility", "可見度下限", f"{defaults.visibility:g}", None),
            ]
            if self.is_elbow:
                adv_entries.append(("hold_ms", "達標維持（毫秒）", str(defaults.hold_ms), None))
            self.float_fields = ("start_angle", "target_angle", "excursion", "visibility")
        for i, (key, label, default, choices) in enumerate(adv_entries):
            row, column = divmod(i, 2)
            self.advanced_frame.columnconfigure(column, weight=1)
            ttk.Label(self.advanced_frame, text=label, wraplength=120).grid(row=row * 2, column=column, sticky="w", pady=(3, 0))
            variable = tk.StringVar(value=default)
            widget = (ttk.Combobox(self.advanced_frame, textvariable=variable, values=choices, state="readonly", width=9)
                      if choices else ttk.Entry(self.advanced_frame, textvariable=variable, width=9))
            widget.grid(row=row * 2 + 1, column=column, sticky="ew", padx=(0, 8))
            self.values[key] = variable
            self.inputs.append(widget)

        self.confirmed = tk.BooleanVar(value=False)
        if self.is_trunk:
            self.mirrored = tk.BooleanVar(value=defaults.mirrored)
            self.mirror_button = ttk.Checkbutton(settings_panel, text="輸入畫面已左右鏡像", variable=self.mirrored)
            self.mirror_button.pack(anchor="w", pady=(4, 0))
            self.inputs.append(self.mirror_button)
            self.mirrored.trace_add("write", lambda *_: self.confirmed.set(False))
        elif self.is_elbow:
            self.values["side"].trace_add("write", lambda *_: self.confirmed.set(False))
        self.confirm_button = ttk.Checkbutton(settings_panel, text=confirm_text.replace("，", "\n"), variable=self.confirmed)
        self.confirm_button.pack(anchor="w", pady=(4, 4))
        policy_text = (
            "沿用影片版試驗參數與計次規則；尚非臨床驗證。預設同步錄影至本機紀錄庫以便回看，取消或失敗時不保留影像。"
            if self.save_video_dir is not None else
            "沿用影片版試驗參數與計次規則；尚非臨床驗證。不自動錄影；本場次停止後可加入紀錄並匯出 JSON。"
        )
        policy_label = ttk.Label(settings_panel, text=policy_text, wraplength=270)
        policy_label.pack(anchor="w")
        footer = ttk.Frame(body)
        footer.pack(side="bottom", fill="x", pady=(8, 0), before=workspace)
        self.metrics = tk.StringVar(value="角度 — ｜ 可確認完整 — ｜ 姿態辨識尚未開始")
        metric_label = ttk.Label(footer, textvariable=self.metrics, wraplength=850)
        metric_label.pack(fill="x", anchor="w")
        self.message = tk.StringVar(value="本機已驗證 MSMF 可讀取 Camo；索引可能隨裝置變動，黑畫面時先核對 Camo 連線。")
        message_label = ttk.Label(footer, textvariable=self.message, wraplength=850)
        message_label.pack(anchor="w", pady=6)
        footer.bind("<Configure>", lambda e: (
            metric_label.configure(wraplength=max(1, e.width-16)),
            message_label.configure(wraplength=max(1, e.width-16))))
        actions = ttk.Frame(footer)
        actions.pack(fill="x")
        self.start_button = ttk.Button(actions, text="開始即時分析", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text="停止並加入紀錄", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.cancel_button = ttk.Button(actions, text="取消本場次", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left")
        self.review_button = ttk.Button(actions, text="同步回看", command=self.review, state="disabled")
        self.review_button.pack(side="right")
        configure_live_styles(self)
        apply_live_styles(self)
        title_label.configure(style="LiveTitle.TLabel")
        policy_label.configure(style="LiveHint.TLabel")
        metric_label.configure(style="LiveMetric.TLabel")
        self.preview.configure(style="LivePreview.TLabel")
        self.preview_area.configure(style="LivePreview.TFrame")
        self.start_button.configure(style="LivePrimary.TButton")
        basic_fields.configure(style="LiveField.TFrame", padding=8)
        for child in basic_fields.winfo_children():
            if isinstance(child, ttk.Label):
                child.configure(style="LiveField.TLabel")
        for child in self.advanced_frame.winfo_children():
            if isinstance(child, ttk.Label):
                child.configure(style="LiveField.TLabel")
        self.advanced_frame.configure(style="Live.TLabelframe")
        scroll_widgets = [self.settings_canvas, settings_panel]
        while scroll_widgets:
            widget = scroll_widgets.pop()
            scroll_widgets.extend(widget.winfo_children())
            if not isinstance(widget, ttk.Combobox):
                widget.bind("<MouseWheel>", self._scroll_settings)
                widget.bind("<Button-4>", self._scroll_settings)
                widget.bind("<Button-5>", self._scroll_settings)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_id = self.after(60, self.poll)

    def _queue_preview_resize(self, event=None):
        if self._preview_png is not None and self._preview_resize_id is None and not self.closing:
            self._preview_resize_id = self.after_idle(self._render_preview)

    def _render_preview(self):
        self._preview_resize_id = None
        if self._preview_png is None or self.closing:
            return
        width = max(1, self.preview.winfo_width() - 24)
        height = max(1, self.preview.winfo_height() - 24)
        key = (self._preview_png, width, height)
        if key == self._preview_render_key:
            return
        try:
            import cv2
            import numpy as np
        except ImportError:
            # Keep the GUI usable in standard-library-only environments.
            source = tk.PhotoImage(master=self, data=self._preview_png)
            factor = max(1, math.ceil(max(source.width()/width, source.height()/height)))
            self.photo = source.subsample(factor, factor)
        else:
            frame = cv2.imdecode(np.frombuffer(self._preview_png, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                raise ValueError("無法解碼鏡頭預覽")
            source_height, source_width = frame.shape[:2]
            scale = min(width/source_width, height/source_height, 1)
            size = (max(1, int(source_width*scale)), max(1, int(source_height*scale)))
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            ppm = f"P6\n{size[0]} {size[1]}\n255\n".encode("ascii") + rgb.tobytes()
            self.photo = tk.PhotoImage(master=self, data=ppm, format="PPM")
        # Some Tk themes send Configure again when the image changes, even
        # though place() keeps the viewport size. Do not redraw that same frame.
        self._preview_render_key = key
        self.preview.configure(image=self.photo, text="")

    def _clear_preview(self, text):
        if self._preview_resize_id is not None:
            self.after_cancel(self._preview_resize_id)
            self._preview_resize_id = None
        self._preview_png = None
        self._preview_render_key = None
        self.preview.configure(image="", text=text)
        self.photo = None

    def toggle_advanced(self):
        self.advanced_visible = not self.advanced_visible
        if self.advanced_visible:
            self.advanced_frame.pack(fill="x", pady=(0, 6), after=self.advanced_toggle)
            self.advanced_toggle.configure(text="▼ 收合進階設定")
        else:
            self.advanced_frame.pack_forget()
            self.advanced_toggle.configure(text="▶ 進階設定")

    def _scroll_settings(self, event):
        if getattr(event, "num", None) in (4, 5):
            steps = -1 if event.num == 4 else 1
        elif event.delta:
            steps = -int(math.copysign(max(1, abs(event.delta)//120), event.delta))
        else:
            return
        self.settings_canvas.yview_scroll(steps, "units")
        return "break"

    def set_running(self, running):
        self.running = running
        self.camo_button.configure(state='disabled' if running or self.launching else 'normal')
        for widget in (*self.inputs, self.confirm_button, self.start_button):
            widget.configure(state="disabled" if running else "readonly" if isinstance(widget, ttk.Combobox) else "normal")
        for widget in (self.stop_button, self.cancel_button):
            widget.configure(state="normal" if running else "disabled")

    def start(self):
        if self.running or self.launching:
            return
        try:
            if not self.can_start():
                raise ValueError("紀錄正在讀寫，請完成後再開始")
            side = "both" if self.is_trunk else LIVE_SIDES.get(self.values["side"].get())
            if side is None:
                raise ValueError("請先選擇活動的本人左側或右側")
            if not self.confirmed.get():
                raise ValueError("請先勾選正面拍攝與雙肩、雙髖確認" if self.is_trunk
                                 else "請先勾選側拍與本人活動側確認")
            index = int(self.values['index'].get())
            backend = self.values['backend'].get()
            subject = self.values['subject'].get().strip()
            params = {key: float(self.values[key].get()) for key in self.float_fields}
            if self.is_elbow or self.is_trunk:
                params['hold_ms'] = int(self.values['hold_ms'].get())
            if self.is_trunk:
                params['mirrored'] = self.mirrored.get()
            settings = self.settings_type(**params)
            validate_camera_input(index, backend, side, subject, settings, exercise=self.exercise)
            options = dict(index=index, backend=backend, side=side, subject_id=subject,
                           settings=settings, exercise=self.exercise, started_at=self.started_at)
            if self.save_video_dir is not None:
                options['save_video_dir'] = str(self.save_video_dir)
            if self.focus_region is not None and self.exercise == "knee_extension":
                options['focus_region'] = self.focus_region
            self.session = CameraSession(**options)
            self.focus_region = None
        except Exception as error:
            self.message.set(f"無法開始：{error}")
            return
        self.analysis = None
        self.review_button.configure(state="disabled")
        self._clear_preview("正在連接鏡頭並載入姿態模型…")
        self.metrics.set("角度 — ｜ 可確認完整 — ｜ 等待影像")
        self.set_running(True)
        self.message.set("正在連接 Camo 與載入模型；可隨時取消，請保持手機 App 開啟。")

    def open_camo(self):
        if self.running or self.launching:
            return
        self.launching = True
        self.camo_button.configure(state='disabled')
        self.start_button.configure(state='disabled')
        self.message.set('正在開啟 Camo Studio…')
        # Paint the disabled controls before the launcher starts. Only geometry
        # and drawing run here; user events and network work remain outside.
        self.update_idletasks()

        def worker():
            try:
                self.launch_results.put((launch_camo(), None))
            except Exception as error:
                self.launch_results.put((None, str(error)))
        threading.Thread(target=worker, daemon=True).start()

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
        try:
            message, error = self.launch_results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.launching = False
            self.camo_button.configure(state='normal')
            self.start_button.configure(state='normal')
            self.message.set(f'開啟失敗：{error}' if error else
                f'{message}。請在手機開啟 Camo Camera 並完成配對，確認 Camo 預覽後回此視窗按「開始即時分析」。')
        if self.running:
            preview, outcome = self.session.poll()
            if preview is not None and self.session.stop_at is None:
                self._preview_png = preview['png']
                self._queue_preview_resize()
                if self.is_trunk:
                    angle = format_trunk_angle(preview['angle'])
                    by_side = preview.get('complete_by_side') or {'left': 0, 'right': 0}
                    self.metrics.set(f"側彎角 {angle} ｜ 左 {by_side['left']} 次／右 {by_side['right']} 次 ｜ {preview['phase']}")
                else:
                    angle = "未知" if preview['angle'] is None else f"{preview['angle']:.1f}°"
                    self.metrics.set(f"{self.angle_label} {angle} ｜ 可確認完整 {preview['complete']} 次 ｜ {preview['phase']}")
                if self.is_trunk and preview['reason'] == 'unreadable_view':
                    reason = ("畫面有多人，請只保留一位受測者" if preview.get('people', 1) > 1
                              else "身體轉離正面或斜坐角度過大，請正對鏡頭坐正（橘框＝暫不計次）")
                else:
                    reason = self.reasons.get(preview['reason'], self.ok_hint)
                self.message.set(f"{preview['time_ms']/1000:.1f} 秒 ｜ 分析 {preview['fps']:.1f} FPS ｜ {reason}")
            if outcome is not None:
                result, error = outcome
                self.set_running(False)
                self._clear_preview("鏡頭已停止；可重新開始新場次")
                if error:
                    self.metrics.set("本場次未產生有效小結")
                    self.message.set(f"分析失敗：{error}。原有紀錄保留，可重試。")
                elif result is None:
                    self.metrics.set("本場次未加入紀錄")
                    self.message.set("已取消或尚未取得影像，未加入本場次；原有紀錄保留。")
                else:
                    self.analysis = result
                    self.on_result(result)
                    if result.trace and result.video_path:
                        self.review_button.configure(state="normal")
                    summary = result.record['summaries']
                    if not summary:
                        self.metrics.set("全程未偵測到人物；沒有有效計次小結")
                    elif self.is_trunk:
                        parts = [f"{SIDE_NAMES[item['side']]} 完整 {item['confirmed_complete']}／部分 {item['partial']}／缺漏 {item['gap_segments']}"
                                 for item in summary]
                        self.metrics.set(" ｜ ".join(parts))
                    else:
                        self.metrics.set(f"完整 {summary[0]['confirmed_complete']} 次 ｜ 部分 {summary[0]['partial']} 次 ｜ 缺漏 {summary[0]['gap_segments']} 段")
                    if result.trace and result.video_path:
                        self.message.set("已加入紀錄並保留本機影片；可按「同步回看」，或至紀錄頁查看。")
                    else:
                        self.message.set("已加入紀錄與小結；尚未寫入檔案，請回主畫面核對並匯出 JSON。")
        if self.closing and not self.running:
            self._clear_preview("")
            self.destroy()
            release_tk_vars(self)
            return
        self.poll_id = self.after(60, self.poll)

    def review(self):
        if self.analysis is None or not self.analysis.trace or not self.analysis.video_path:
            return
        from .review import ReviewWindow
        self.review_windows.append(ReviewWindow(self, self.analysis))

    def close(self):
        if self.running:
            self.closing = True
            self.cancel()
            return
        for window in self.review_windows:
            if window.winfo_exists():
                window.close()
        self.after_cancel(self.poll_id)
        self._clear_preview("")
        self.destroy()
        release_tk_vars(self)
