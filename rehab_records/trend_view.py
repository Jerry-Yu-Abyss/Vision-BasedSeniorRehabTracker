"""Cross-day count & ROM trend charts using pure Tkinter Canvas (no extra deps)."""

from collections import Counter
import math
import tkinter as tk
from tkinter import ttk

from .contract import _timestamp
from .gui import EXERCISE_NAMES, SIDE_NAMES, STATUS_NAMES
from .temporal_model import MOVEMENTS, adaptive_target, angle_to_progress


SIDE_BY_LABEL = {"本人左側": "left", "本人右側": "right"}
EXERCISE_BY_LABEL = {label: key for key, label in EXERCISE_NAMES.items()}
# 紀錄契約的動作鍵 → temporal_model 的動作鍵
MOVEMENT_BY_EXERCISE = {
    "knee_extension": "knee_extension",
    "elbow_flexion_extension": "elbow_flexion",
    "trunk_side_bend": "trunk_lateral",
}
MIN_ADAPTIVE_SESSIONS = 3  # 少於此場次數不做個人化調整，誠實顯示紀錄不足


def _peak_angle(point, movement):
    """取一場次的峰值角度（完成幅度最大處），無角度資料回傳 None。"""
    low, high = point.get("min_angle_deg"), point.get("max_angle_deg")
    if low is None or high is None:
        return None
    spec = MOVEMENTS[movement]
    if movement == "trunk_lateral":
        return max(abs(low), abs(high))
    return high if spec["full_angle"] > spec["rest_angle"] else low


def adaptive_advice(points, exercise):
    """依個案歷史場次峰值幅度，給適應性個人化目標與簡單建議。

    輔助性建議、非診斷；門檻為工程占位值，待復健治療師確認。
    紀錄不足時不假裝個人化，顯示暫用固定目標。
    """
    movement = MOVEMENT_BY_EXERCISE[exercise]
    spec = MOVEMENTS[movement]
    peaks = [angle for angle in (_peak_angle(p, movement) for p in points) if angle is not None]
    fixed = spec["full_angle"]
    if len(peaks) < MIN_ADAPTIVE_SESSIONS:
        return dict(
            ready=False,
            headline=f"個別化建議：紀錄不足（目前 {len(peaks)} 場有角度資料，需至少 {MIN_ADAPTIVE_SESSIONS} 場），暫用固定目標 {fixed:.0f}°。",
            detail="累積足夠場次後自動依個人幅度調整。輔助建議、非診斷，門檻待治療師確認。",
        )
    history = [angle_to_progress(angle, movement) for angle in peaks]
    result = adaptive_target(history, movement)
    current = peaks[-1]
    return dict(
        ready=True,
        headline=(
            f"個別化建議：個人目標角度約 {result['target_angle']:.0f}°"
            f"（完整幅度 {result['target_factor'] * 100:.0f}%），最近一場峰值 {current:.0f}°，"
            f"固定目標為 {fixed:.0f}°。"
        ),
        detail=(
            f"依最近 {min(len(peaks), 20)} 場峰值第 70 百分位調整；吃力或疼痛請降低並告知治療師。"
            "輔助建議、非診斷，門檻待治療師確認。"
        ),
        target_angle=result["target_angle"],
        target_factor=result["target_factor"],
    )


def build_trend_series(records, *, subject_id, exercise, side):
    """Build chronological per-session points for one subject, exercise, and side."""
    matched = []
    for record in records:
        if record["subject_id"] != subject_id or record["exercise"] != exercise:
            continue
        if side not in record["sides"]:
            continue
        stamp = _timestamp(record["started_at"], "started_at")
        matched.append((stamp, record))
    matched.sort(key=lambda item: (item[0], item[1]["record_id"]))

    date_totals = Counter(stamp.date().isoformat() for stamp, _ in matched)
    date_seen = Counter()
    points = []
    for stamp, record in matched:
        local_date = stamp.date().isoformat()
        date_seen[local_date] += 1
        short_date = local_date[5:]  # MM-DD
        label = f"{short_date} #{date_seen[local_date]}" if date_totals[local_date] > 1 else short_date
        summary = None
        if record["summaries"] is not None:
            summary = next((item for item in record["summaries"] if item["side"] == side), None)
        points.append(dict(
            record_id=record["record_id"],
            started_at=record["started_at"],
            local_date=local_date,
            label=label,
            status=record["status"],
            confirmed_complete=summary["confirmed_complete"] if summary else None,
            partial=summary["partial"] if summary else None,
            gap_segments=summary["gap_segments"] if summary else None,
            actual_complete_total=summary["actual_complete_total"] if summary else None,
            min_angle_deg=summary.get("min_angle_deg") if summary else None,
            max_angle_deg=summary.get("max_angle_deg") if summary else None,
            rom_deg=summary.get("rom_deg") if summary else None,
            uncertain=(summary is None or summary["actual_complete_total"] is None),
        ))
    return points


def summarize_trend(points):
    """Summarize latest vs previous session without falsely claiming decline on gaps."""
    if not points:
        return dict(
            headline="此條件下尚無紀錄，完成分析後將自動更新趨勢。",
            warning="",
            has_uncertain=False,
        )
    latest = points[-1]
    has_uncertain = any(p["uncertain"] for p in points)
    warning = (
        "提醒：標示「?」與橘色虛線的場次含無法判定缺漏或無有效小結，實際總數未知，不可直接認定次數退步。"
        if has_uncertain else ""
    )
    parts = [f"共 {len(points)} 次紀錄（最新：{latest['local_date']}）"]
    if latest["confirmed_complete"] is None:
        parts.append(f"最新場次狀態「{STATUS_NAMES.get(latest['status'], latest['status'])}」，無有效計次")
    elif latest["uncertain"]:
        parts.append(f"最新可確認完整 {latest['confirmed_complete']} 次（含 {latest['gap_segments']} 段缺漏，實際總數未知）")
    else:
        count_text = f"最新完整 {latest['confirmed_complete']} 次"
        if len(points) >= 2:
            prev = points[-2]
            if not prev["uncertain"] and prev["confirmed_complete"] is not None:
                delta = latest["confirmed_complete"] - prev["confirmed_complete"]
                sign = "+" if delta > 0 else ""
                count_text += f"（較前次 {sign}{delta} 次）"
            else:
                count_text += "（前次含缺漏，次數增減無法直接比較）"
        parts.append(count_text)

    if latest["rom_deg"] is not None:
        rom_text = f"最新活動度 ROM {latest['rom_deg']:.1f}°（{latest['min_angle_deg']:.1f}°–{latest['max_angle_deg']:.1f}°）"
        if len(points) >= 2 and points[-2]["rom_deg"] is not None:
            delta_rom = round(latest["rom_deg"] - points[-2]["rom_deg"], 1)
            sign = "+" if delta_rom > 0 else ""
            rom_text += f"（較前次 {sign}{delta_rom:.1f}°）"
        parts.append(rom_text)
    else:
        parts.append("最新場次無角度 ROM 資料")
    return dict(headline=" ｜ ".join(parts), warning=warning, has_uncertain=has_uncertain)


class TrendView(ttk.Frame):
    """Interactive cross-day count & ROM trend tab that auto-refreshes on new records."""

    def __init__(self, parent, *, on_select_record=None):
        super().__init__(parent, padding=6)
        self.on_select_record = on_select_record
        self.records = []
        self.points = []
        self.selected_index = None
        self._point_xs = []

        ttk.Label(self, text="個別病患跨日趨勢與比較", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text="選擇個案、動作與本人側別檢視跨日完整次數與活動度（ROM）變化；新增紀錄時自動更新。",
            foreground="#586b7c",
        ).pack(anchor="w", pady=(2, 8))

        controls = ttk.LabelFrame(self, text="趨勢對象", padding=4)
        controls.pack(fill="x")
        self.subject_var = tk.StringVar(value="")
        self.exercise_var = tk.StringVar(value=EXERCISE_NAMES["knee_extension"])
        self.side_var = tk.StringVar(value="本人右側")

        for col, (label, var, values, width) in enumerate((
            ("個案代碼", self.subject_var, [], 22),
            ("動作項目", self.exercise_var, list(EXERCISE_NAMES.values()), 22),
            ("本人側別", self.side_var, list(SIDE_BY_LABEL), 14),
        )):
            controls.columnconfigure(col, weight=1)
            ttk.Label(controls, text=label).grid(row=0, column=col, sticky="w")
            box = ttk.Combobox(controls, textvariable=var, values=values, state="readonly", width=width)
            box.grid(row=1, column=col, sticky="ew", padx=(0, 8), pady=(3, 0))
            if col == 0:
                self.subject_box = box
                box.bind("<<ComboboxSelected>>", lambda _event: self.on_subject_changed())
            elif col == 1:
                self.exercise_box = box
                box.bind("<<ComboboxSelected>>", lambda _event: self.on_exercise_changed())
            else:
                self.side_box = box
                box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())

        self.jump_button = ttk.Button(controls, text="在紀錄頁檢視此場次", command=self.jump_to_selected, state="disabled")
        self.jump_button.grid(row=1, column=3, padx=(4, 0), pady=(3, 0))

        self.headline_var = tk.StringVar(value="尚無紀錄，完成分析或載入本機庫後將自動顯示跨日趨勢。")
        ttk.Label(self, textvariable=self.headline_var, font=("Microsoft JhengHei UI", 10, "bold"),
                  foreground="#19364b", wraplength=1040).pack(anchor="w", pady=(8, 2))
        self.warning_var = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.warning_var, foreground="#9a5017", wraplength=1040).pack(anchor="w", pady=(0, 6))

        adaptive_frame = ttk.LabelFrame(self, text="適應性個別化建議（依個人完成幅度自動調整目標）", padding=4)
        adaptive_frame.pack(fill="x", pady=(0, 6))
        self.adaptive_var = tk.StringVar(value="個別化建議：尚無紀錄。")
        ttk.Label(adaptive_frame, textvariable=self.adaptive_var, font=("Microsoft JhengHei UI", 10, "bold"),
                  foreground="#116d78", wraplength=1040).pack(anchor="w")
        self.adaptive_detail_var = tk.StringVar(value="")
        ttk.Label(adaptive_frame, textvariable=self.adaptive_detail_var, foreground="#586b7c",
                  wraplength=1040).pack(anchor="w", pady=(2, 0))

        charts = ttk.Frame(self)
        charts.pack(fill="both", expand=True)
        charts.rowconfigure(0, weight=1)
        charts.rowconfigure(1, weight=1)
        charts.columnconfigure(0, weight=1)

        count_frame = ttk.LabelFrame(charts, text="跨日完整次數（青色實心＝可確認總數 ｜ 橘色虛線與 ?＝含缺漏，實際總數未知）", padding=6)
        count_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        self.count_canvas = tk.Canvas(count_frame, height=90, background="white",
                                      highlightthickness=1, highlightbackground="#ccd6df")
        self.count_canvas.pack(fill="both", expand=True)
        self.count_canvas.bind("<Configure>", lambda _e: self.draw_charts())
        self.count_canvas.bind("<Button-1>", self.on_canvas_click)

        rom_frame = ttk.LabelFrame(charts, text="跨日活動度 ROM 趨勢（度；0.1.0 舊紀錄或無有效影格時不補假零值）", padding=6)
        rom_frame.grid(row=1, column=0, sticky="nsew")
        self.rom_canvas = tk.Canvas(rom_frame, height=90, background="white",
                                    highlightthickness=1, highlightbackground="#ccd6df")
        self.rom_canvas.pack(fill="both", expand=True)
        self.rom_canvas.bind("<Configure>", lambda _e: self.draw_charts())
        self.rom_canvas.bind("<Button-1>", self.on_canvas_click)

        self.inspect_var = tk.StringVar(value="點選圖表上任一場次節點，可查看詳細數值並跳轉至紀錄頁。")
        ttk.Label(self, textvariable=self.inspect_var, foreground="#354857", wraplength=1040).pack(anchor="w", pady=(6, 0))

    def set_records(self, records):
        """Update trend data from the latest records list (called automatically on changes)."""
        self.records = list(records)
        subjects = sorted({r["subject_id"] for r in self.records})
        self.subject_box.configure(values=subjects)
        if not subjects:
            self.subject_var.set("")
            self.refresh()
            return
        # Keep current subject if still present; otherwise auto-pick the newest record's context.
        latest = max(self.records, key=lambda r: (_timestamp(r["started_at"], "started_at"), r["record_id"]))
        if self.subject_var.get() not in subjects:
            self.subject_var.set(latest["subject_id"])
            self.exercise_var.set(EXERCISE_NAMES[latest["exercise"]])
            self.side_var.set(SIDE_NAMES[latest["sides"][0]])
        self.refresh()

    def on_subject_changed(self):
        subject = self.subject_var.get()
        exercise = EXERCISE_BY_LABEL.get(self.exercise_var.get(), "knee_extension")
        side = SIDE_BY_LABEL.get(self.side_var.get(), "right")
        if subject and not build_trend_series(self.records, subject_id=subject, exercise=exercise, side=side):
            subject_records = [r for r in self.records if r["subject_id"] == subject]
            if subject_records:
                latest = max(subject_records, key=lambda r: (_timestamp(r["started_at"], "started_at"), r["record_id"]))
                self.exercise_var.set(EXERCISE_NAMES[latest["exercise"]])
                self.side_var.set(SIDE_NAMES[latest["sides"][0]])
        self.refresh()

    def on_exercise_changed(self):
        subject = self.subject_var.get()
        exercise = EXERCISE_BY_LABEL.get(self.exercise_var.get(), "knee_extension")
        side = SIDE_BY_LABEL.get(self.side_var.get(), "right")
        if subject and not build_trend_series(self.records, subject_id=subject, exercise=exercise, side=side):
            other = "left" if side == "right" else "right"
            if build_trend_series(self.records, subject_id=subject, exercise=exercise, side=other):
                self.side_var.set(SIDE_NAMES[other])
        self.refresh()

    def refresh(self):
        subject = self.subject_var.get()
        exercise = EXERCISE_BY_LABEL.get(self.exercise_var.get(), "knee_extension")
        side = SIDE_BY_LABEL.get(self.side_var.get(), "right")
        self.points = build_trend_series(self.records, subject_id=subject, exercise=exercise, side=side) if subject else []
        summary = summarize_trend(self.points)
        headline = summary["headline"]
        if not self.points and subject:
            other = "left" if side == "right" else "right"
            other_points = build_trend_series(self.records, subject_id=subject, exercise=exercise, side=other)
            if other_points:
                headline = (f"目前條件（{EXERCISE_NAMES[exercise]}／{SIDE_NAMES[side]}）尚無紀錄；"
                            f"此動作在「{SIDE_NAMES[other]}」有 {len(other_points)} 筆紀錄，可切換側別查看。")
        self.headline_var.set(headline)
        self.warning_var.set(summary["warning"])
        advice = adaptive_advice(self.points, exercise)
        self.adaptive_var.set(advice["headline"])
        self.adaptive_detail_var.set(advice["detail"])
        self.selected_index = len(self.points) - 1 if self.points else None
        self._update_inspect_text()
        self.draw_charts()

    def _update_inspect_text(self):
        if self.selected_index is None or not (0 <= self.selected_index < len(self.points)):
            self.inspect_var.set("點選圖表上任一場次節點，可查看詳細數值並跳轉至紀錄頁。")
            self.jump_button.configure(state="disabled")
            return
        point = self.points[self.selected_index]
        self.jump_button.configure(state="normal" if self.on_select_record is not None else "disabled")
        if point["confirmed_complete"] is None:
            count_desc = f"無有效小結（{STATUS_NAMES.get(point['status'], point['status'])}）"
        elif point["uncertain"]:
            count_desc = f"可確認完整 {point['confirmed_complete']} 次、部分 {point['partial']} 次、缺漏 {point['gap_segments']} 段（實際總數未知）"
        else:
            count_desc = f"完整 {point['confirmed_complete']} 次、部分 {point['partial']} 次、無缺漏"
        rom_desc = (f"ROM {point['rom_deg']:.1f}°（{point['min_angle_deg']:.1f}°–{point['max_angle_deg']:.1f}°）"
                    if point["rom_deg"] is not None else "無角度 ROM 資料")
        self.inspect_var.set(f"目前檢視：{point['started_at'].replace('T', ' ')} ｜ {count_desc} ｜ {rom_desc}")

    def jump_to_selected(self):
        if self.on_select_record is None or self.selected_index is None:
            return
        if 0 <= self.selected_index < len(self.points):
            self.on_select_record(self.points[self.selected_index]["record_id"])

    def on_canvas_click(self, event):
        if not self._point_xs or not self.points:
            return
        nearest = min(range(len(self._point_xs)), key=lambda i: abs(self._point_xs[i] - event.x))
        self.selected_index = nearest
        self._update_inspect_text()
        self.draw_charts()

    def _x_positions(self, width, count):
        left, right = 54, max(80, width - 26)
        if count <= 1:
            return [(left + right) / 2]
        step = (right - left) / (count - 1)
        return [left + i * step for i in range(count)]

    def draw_charts(self):
        self._draw_count_chart()
        self._draw_rom_chart()

    def _draw_empty(self, canvas, message):
        canvas.delete("all")
        w = max(120, canvas.winfo_width())
        h = max(80, canvas.winfo_height())
        canvas.create_text(w / 2, h / 2, text=message, fill="#687786", font=("Microsoft JhengHei UI", 10))

    def _draw_count_chart(self):
        c = self.count_canvas
        if not self.points:
            self._point_xs = []
            self._draw_empty(c, "此條件下尚無跨日次數資料")
            return
        c.delete("all")
        w = max(240, c.winfo_width())
        h = max(120, c.winfo_height())
        top, bottom = 22, h - 28
        left, right = 54, max(80, w - 26)
        xs = self._x_positions(w, len(self.points))
        self._point_xs = xs
        values = [p["confirmed_complete"] for p in self.points if p["confirmed_complete"] is not None]
        ymax = max(5, math.ceil(max(values, default=4) * 1.25))

        def y_of(val):
            return bottom - (bottom - top) * (val / ymax)

        for tick in (0, ymax // 2, ymax):
            y = y_of(tick)
            c.create_line(left, y, right, y, fill="#e6edf2")
            c.create_text(left - 8, y, text=str(tick), anchor="e", fill="#687786", font=("Microsoft JhengHei UI", 9))

        bar_half = min(20, max(8, (right - left) / max(1, len(self.points) * 3.5)))
        # Draw bars first, then connecting lines & markers on top.
        coords = []
        for i, point in enumerate(self.points):
            x = xs[i]
            val = point["confirmed_complete"]
            is_sel = i == self.selected_index
            if is_sel:
                c.create_rectangle(x - bar_half - 5, top - 4, x + bar_half + 5, bottom + 2,
                                   fill="#eef7f8", outline="#116d78", dash=(2, 2))
            if val is None:
                c.create_text(x, (top + bottom) / 2, text="—", fill="#9a5017", font=("Microsoft JhengHei UI", 11, "bold"))
                coords.append(None)
            else:
                y = y_of(val)
                if point["uncertain"]:
                    c.create_rectangle(x - bar_half, y, x + bar_half, bottom,
                                       fill="#fff1d6", outline="#d97706", width=2, dash=(4, 2))
                    label = f"≥{val}?"
                    color = "#b45309"
                else:
                    c.create_rectangle(x - bar_half, y, x + bar_half, bottom,
                                       fill="#cce9ec", outline="#116d78", width=1.5)
                    label = f"{val}"
                    color = "#116d78"
                c.create_text(x, max(top - 8, y - 10), text=label, fill=color, font=("Microsoft JhengHei UI", 9, "bold"))
                coords.append((x, y, point["uncertain"]))
            c.create_text(x, bottom + 13, text=point["label"], fill="#354857", font=("Microsoft JhengHei UI", 9))

        for i in range(len(coords) - 1):
            a, b = coords[i], coords[i + 1]
            if a is None or b is None:
                continue
            uncertain_edge = a[2] or b[2]
            c.create_line(a[0], a[1], b[0], b[1],
                          fill="#d97706" if uncertain_edge else "#116d78",
                          width=2, dash=(4, 3) if uncertain_edge else ())
        for item in coords:
            if item is None:
                continue
            x, y, unc = item
            c.create_oval(x - 4, y - 4, x + 4, y + 4,
                          fill="white" if unc else "#116d78",
                          outline="#d97706" if unc else "#116d78", width=2)

    def _draw_rom_chart(self):
        c = self.rom_canvas
        if not self.points:
            self._draw_empty(c, "此條件下尚無活動度 ROM 資料")
            return
        rom_values = [p["rom_deg"] for p in self.points if p["rom_deg"] is not None]
        if not rom_values:
            self._draw_empty(c, "此批紀錄為舊版格式或無有效角度（尚無 ROM 數據）")
            return
        c.delete("all")
        w = max(240, c.winfo_width())
        h = max(120, c.winfo_height())
        top, bottom = 22, h - 28
        left, right = 54, max(80, w - 26)
        xs = self._x_positions(w, len(self.points))
        ymax = max(30, math.ceil(max(rom_values) / 15) * 15)

        def y_of(val):
            return bottom - (bottom - top) * (val / ymax)

        for tick in (0, ymax // 2, ymax):
            y = y_of(tick)
            c.create_line(left, y, right, y, fill="#e6edf2")
            c.create_text(left - 8, y, text=f"{tick}°", anchor="e", fill="#687786", font=("Microsoft JhengHei UI", 9))

        coords = []
        for i, point in enumerate(self.points):
            x = xs[i]
            if i == self.selected_index:
                c.create_line(x, top - 4, x, bottom + 2, fill="#116d78", dash=(2, 2))
            val = point["rom_deg"]
            if val is None:
                c.create_text(x, (top + bottom) / 2, text="無角度", fill="#8a99a8", font=("Microsoft JhengHei UI", 8))
                coords.append(None)
            else:
                y = y_of(val)
                coords.append((x, y, point["uncertain"], val))
            c.create_text(x, bottom + 13, text=point["label"], fill="#354857", font=("Microsoft JhengHei UI", 9))

        for i in range(len(coords) - 1):
            a, b = coords[i], coords[i + 1]
            if a is None or b is None:
                continue
            uncertain_edge = a[2] or b[2]
            c.create_line(a[0], a[1], b[0], b[1],
                          fill="#d97706" if uncertain_edge else "#1d4ed8",
                          width=2, dash=(4, 3) if uncertain_edge else ())
        for item in coords:
            if item is None:
                continue
            x, y, unc, val = item
            color = "#d97706" if unc else "#1d4ed8"
            c.create_oval(x - 4.5, y - 4.5, x + 4.5, y + 4.5,
                          fill="white" if unc else color, outline=color, width=2)
            c.create_text(x, max(top - 8, y - 11), text=f"{val:.1f}°", fill=color, font=("Microsoft JhengHei UI", 9, "bold"))
