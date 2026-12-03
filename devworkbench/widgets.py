"""Small standard-library Tk widgets used by the local development workbench."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class ScrollFrame(tk.Frame):
    """A frame with an independent vertical scrollbar and natural wheel handling."""

    def __init__(self, parent, *, background="#f2f5f9", **kwargs):
        super().__init__(parent, background=background, **kwargs)
        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=background)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._resize_region)
        self.canvas.bind("<Configure>", self._resize_width)
        self._wheel_tag = f"ScrollFrame-{id(self)}"
        self.bind_class(self._wheel_tag, "<MouseWheel>", self._wheel)
        self.bind_class(self._wheel_tag, "<Button-4>", lambda _: self.canvas.yview_scroll(-3, "units"))
        self.bind_class(self._wheel_tag, "<Button-5>", lambda _: self.canvas.yview_scroll(3, "units"))
        self.attach_wheel(self.canvas)

    def _resize_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize_width(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)

    def _wheel(self, event):
        delta = int(-event.delta / 120)
        self.canvas.yview_scroll(delta if delta else (-1 if event.delta > 0 else 1), "units")
        return "break"

    def attach_wheel(self, widget):
        """Apply one wheel bindtag recursively; does not replace button bindings."""
        tags = widget.bindtags()
        if self._wheel_tag not in tags:
            widget.bindtags((tags[0], self._wheel_tag) + tags[1:])
        for child in widget.winfo_children():
            self.attach_wheel(child)


def clear(frame):
    for child in frame.winfo_children():
        child.destroy()
