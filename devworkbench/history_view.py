"""Scrollable Tk canvas displaying real Git commit and merge connections."""
import tkinter as tk
from tkinter import ttk
from .git_history import layout_history

COLORS = ('#e87916', '#3689df', '#8a5bd1', '#078d83', '#d34b76', '#7c8923')


class HistoryView(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg='white')
        self.canvas = tk.Canvas(self, bg='white', highlightthickness=0)
        yscroll = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        xscroll = ttk.Scrollbar(self, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        yscroll.grid(row=0, column=1, sticky='ns')
        xscroll.grid(row=1, column=0, sticky='ew')
        self.canvas.grid(row=0, column=0, sticky='nsew')
        self.detail = tk.Text(self, height=5, wrap='word', bg='#edf3f9', relief='flat',
                              padx=12, pady=8, font=('Microsoft JhengHei UI', 10), state='disabled')
        self.detail.grid(row=2, column=0, columnspan=2, sticky='ew')
        self.canvas.bind('<MouseWheel>', lambda e: self.canvas.yview_scroll(-int(e.delta / 120) or (-1 if e.delta > 0 else 1), 'units'))
        self.canvas.bind('<Button-4>', lambda _: self.canvas.yview_scroll(-3, 'units'))
        self.canvas.bind('<Button-5>', lambda _: self.canvas.yview_scroll(3, 'units'))
        self.canvas.configure(takefocus=True)
        self.canvas.bind('<Up>', lambda _: self.select(max(0, self.selected - 1)))
        self.canvas.bind('<Down>', lambda _: self.select(min(len(self.rows) - 1, self.selected + 1)))
        self.rows = []
        self.selected = -1

    def display(self, data):
        self.canvas.delete('all')
        self.rows = layout_history(data.get('commits', []))
        self.selected = -1
        lane_count = max((r['lane'] for r in self.rows), default=0) + 1
        text_x = max(100, 30 + lane_count * 28)
        self.width = max(1050, text_x + 880)
        cursor = 0
        for row in self.rows:
            row['top'] = cursor
            row['height'] = 56 if row['refs'] else 34
            row['y'] = cursor + (30 if row['refs'] else 17)
            cursor += row['height']
        positions = {r['sha']: (30 + r['lane'] * 28, r['y']) for r in self.rows}
        for row in self.rows:
            x, y = positions[row['sha']]
            color = COLORS[row['lane'] % len(COLORS)]
            for parent in row['parents']:
                if parent in positions:
                    px, py = positions[parent]
                    self.canvas.create_line(x, y, x, py - 18, px, py, fill=color, width=2)
                else:
                    self.canvas.create_line(x, y, x, y + 24, fill=color, width=2, dash=(3, 3))
            self.canvas.create_oval(x-5, y-5, x+5, y+5, fill='white' if len(row['parents']) > 1 else color,
                                    outline=color, width=2, tags=(f"commit-{row['row']}",))
        for row in self.rows:
            y = positions[row['sha']][1]
            tag = f"commit-{row['row']}"
            self.canvas.create_rectangle(text_x-9, row['top']+1, self.width, row['top']+row['height']-1, fill='white', outline='', tags=(tag,))
            self.canvas.create_text(text_x, y+(8 if row['refs'] else 0), text=f"{row['sha'][:8]}  {row['subject']}", anchor='w', fill='#1b2d43',
                                    font=('Microsoft JhengHei UI', 11, 'bold'), tags=(tag,))
            if row['refs']:
                self.canvas.create_text(text_x, y-13, text='  |  '.join(row['refs']), anchor='w',
                                        fill='#087f8c', font=('Microsoft JhengHei UI', 10, 'bold'), tags=(tag,))
            self.canvas.tag_bind(tag, '<Button-1>', lambda _, i=row['row']: self.select(i))
        self.canvas.configure(scrollregion=(0, 0, max(self.width, self.canvas.bbox('all')[2] if self.rows else 0), max(100, cursor+24)))
        if self.rows:
            self.select(0)
        else:
            self.detail.configure(state='normal')
            self.detail.delete('1.0', 'end')
            self.detail.insert('end', '尚無提交圖資料，請按「讀取本機提交圖」或「更新遠端提交圖」。')
            self.detail.configure(state='disabled')

    def select(self, index):
        if not 0 <= index < len(self.rows):
            return
        self.selected = index
        row = self.rows[index]
        self.canvas.delete('selection')
        self.canvas.create_rectangle(14, row['top']+1, self.width, row['top']+row['height']-1, outline='#2563b8', width=2, tags='selection')
        self.canvas.focus_set()
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('end', f"SHA：{row['sha']}\n父提交：{', '.join(row['parents']) or '初始提交'}\n"
                           f"作者：{row['author']}　時間：{row['date']}\n分支標記：{', '.join(row['refs']) or '無'}\n{row['message']}")
        self.detail.configure(state='disabled')
