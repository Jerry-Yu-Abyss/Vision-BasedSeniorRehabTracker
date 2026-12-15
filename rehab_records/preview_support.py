"""Shared main-thread preview fitting and settings scrolling for analysis dialogs."""

import math
import tkinter as tk


class PreviewSupport:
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

    def _scroll_settings(self, event):
        if getattr(event, "num", None) in (4, 5):
            steps = -1 if event.num == 4 else 1
        elif event.delta:
            steps = -int(math.copysign(max(1, abs(event.delta)//120), event.delta))
        else:
            return
        self.settings_canvas.yview_scroll(steps, "units")
        return "break"
