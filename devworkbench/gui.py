"""Tkinter desktop views for real GitHub work and isolated local environments."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from .environment import EnvironmentManager
from .github_service import GitHubService
from .widgets import ScrollFrame, clear
from .git_history import read_history
from .history_view import HistoryView
from .workflow import WorkflowManager
from .workflow_view import WorkflowView


BG = "#f2f5f9"
WHITE = "#ffffff"
NAV = "#14253b"
TEXT = "#1b2d43"
MUTED = "#68798e"
LINE = "#dce4ed"
BLUE = "#2563b8"
TEAL = "#087f8c"
RED = "#b43c3c"
FONT = "Microsoft JhengHei UI"
STATES = {"todo": "待辦", "in_progress": "進行中", "review": "等待審查", "done": "已完成"}
STATE_COLORS = {"todo": "#71849b", "in_progress": BLUE, "review": "#a26b19", "done": TEAL}


class WorkbenchApp(WorkflowView, tk.Tk):
    """All Tk access stays on the main thread; blocking services use one worker."""

    def __init__(self, root: Path, *, auto_sync: bool = True):
        super().__init__()
        self.project_root = Path(root).resolve()
        self.title("復健專題 · 開發工作台")
        width = min(1280, self.winfo_screenwidth() - 80)
        height = min(780, self.winfo_screenheight() - 100)
        self.geometry(f"{max(1000, width)}x{max(650, height)}")
        self.minsize(1000, 650)
        self.configure(bg=BG)
        self.option_add("*Font", (FONT, 11))
        self.option_add("*tearOff", False)
        self.github = GitHubService(self.project_root)
        self.environment = EnvironmentManager(self.project_root)
        self.workflow = WorkflowManager(self.project_root)
        self.state = self.github.snapshot()
        self.env_catalog = self.environment.catalog()
        self.environments = []
        self.selected_environment = None
        self.current_page = "workflow"
        self.busy = False
        self._closed = False
        self._events = queue.Queue()
        self._action_buttons = []
        self._secrets = set()
        self._logs = []
        self._env_loaded = False
        self._history_data = None
        self._auto_history = auto_sync
        self._history_loading = False
        self._branch_tab = 'graph'
        self._drop_targets = []
        self._drag = None
        self._drag_ghost = None
        self._last_error = ""
        self._search = tk.StringVar()
        self._member_filter = tk.StringVar(value="全部組員")
        self._env_name = tk.StringVar(value="rehab-dev")
        self._profile_name = tk.StringVar()
        self._download_models = tk.BooleanVar(value=True)
        self._status_text = tk.StringVar(value="準備就緒")
        self._sync_text = tk.StringVar()
        self._local_branch_text = tk.StringVar(value="正在讀取本機分支與工作目錄…")
        self.local_branch = "讀取中"
        self.local_dirty = None
        self._init_workflow()
        self._styles()
        self._shell()
        self._load_local_git()
        self.show_page("workflow")
        self._update_header()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(75, self._poll)
        if auto_sync:
            self.after(250, self.sync)

    def _styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TButton", padding=(13, 8), font=(FONT, 10), background=WHITE, foreground=TEXT, bordercolor=LINE)
        style.map("TButton", background=[("active", "#e6eff8"), ("disabled", "#edf0f4")], foreground=[("disabled", "#91a0af")])
        style.configure("Primary.TButton", background=BLUE, foreground=WHITE, bordercolor=BLUE)
        style.map("Primary.TButton", background=[("active", "#1c4e91"), ("disabled", "#c4d1df")], foreground=[("disabled", WHITE)])
        style.configure("TEntry", padding=7, fieldbackground=WHITE)
        style.configure("TCombobox", padding=7, fieldbackground=WHITE)
        style.configure("TCheckbutton", background=BG, foreground=TEXT)
        style.configure("Treeview", rowheight=31, background=WHITE, fieldbackground=WHITE, foreground=TEXT, font=(FONT, 10), borderwidth=0)
        style.configure("Treeview.Heading", padding=(8, 8), background="#eaf0f6", foreground=MUTED, font=(FONT, 10, "bold"))
        style.map("Treeview", background=[("selected", "#dceafa")], foreground=[("selected", TEXT)])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(17, 9), font=(FONT, 10))

    def _label(self, parent, text="", *, fg=TEXT, bg=None, size=11, bold=False, **kwargs):
        return tk.Label(parent, text=text, fg=fg, bg=bg or parent.cget("bg"), font=(FONT, size, "bold" if bold else "normal"), **kwargs)

    def _button(self, parent, text, command, *, primary=False, auth=False, **kwargs):
        button = ttk.Button(parent, text=text, command=command, style="Primary.TButton" if primary else "TButton", **kwargs)
        self._action_buttons.append((button, auth))
        self._set_button_state(button, auth)
        return button

    def _set_button_state(self, button, auth):
        allowed = not self.busy and (not auth or bool(self.state.get("auth", {}).get("can_write")))
        try:
            button.configure(state="normal" if allowed else "disabled")
        except tk.TclError:
            pass

    def _refresh_buttons(self):
        live = []
        for button, auth in self._action_buttons:
            try:
                if button.winfo_exists():
                    self._set_button_state(button, auth)
                    live.append((button, auth))
            except tk.TclError:
                pass
        self._action_buttons = live

    def _shell(self):
        self.nav = tk.Frame(self, bg=NAV, width=206)
        self.nav.pack(side="left", fill="y")
        self.nav.pack_propagate(False)
        self._label(self.nav, "REHAB / TEAM", fg="#8ccbd7", size=10, bold=True).pack(anchor="w", padx=25, pady=(28, 7))
        self._label(self.nav, "開發工作台", fg=WHITE, size=19, bold=True).pack(anchor="w", padx=24)
        self._label(self.nav, "讓任務與開發環境保持同步", fg="#a9b8cb", size=9).pack(anchor="w", padx=24, pady=(8, 35))
        self.nav_buttons = {}
        for key, title, subtitle in (("workflow", "開始這次工作", "開工 · 繼續 · 測試 · 送審"), ("board", "工作看板", "待辦 · 分派 · 工作進度"), ("branches", "分支追蹤", "Git 分支 · Pull Requests"), ("environment", "環境管理", "虛擬環境 · 套件 · 模型"), ("connection", "連線設定", "GitHub 帳號與存取")):
            item = tk.Frame(self.nav, bg=NAV, cursor="hand2", padx=22, pady=13)
            item.pack(fill="x", padx=10, pady=3)
            a = self._label(item, title, fg=WHITE, size=12, bold=True, anchor="w")
            a.pack(fill="x")
            b = self._label(item, subtitle, fg="#9cafc6", size=9, anchor="w")
            b.pack(fill="x", pady=(4, 0))
            for widget in (item, a, b):
                widget.bind("<Button-1>", lambda _event, k=key: self.show_page(k))
            item.bind("<Return>", lambda _event, k=key: self.show_page(k))
            item.configure(takefocus=True)
            self.nav_buttons[key] = item
        bottom = tk.Frame(self.nav, bg=NAV)
        bottom.pack(side="bottom", fill="x", padx=24, pady=25)
        for label, relative in (("專案協作手冊", "docs/collaboration/README.md"),):
            link = self._label(bottom, label, fg="#abc9e5", size=10, cursor="hand2", anchor="w")
            link.pack(fill="x", pady=7)
            link.bind("<Button-1>", lambda _event, p=relative: self._open_local(p))
        self._label(bottom, "先選任務，再交給 Codex", fg="#7f94ad", size=9, anchor="w").pack(fill="x", pady=(22, 0))
        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        header = tk.Frame(main, bg=WHITE, padx=28, pady=18)
        header.pack(fill="x")
        left = tk.Frame(header, bg=WHITE)
        left.pack(side="left", fill="x", expand=True)
        self._label(left, self.state.get("repository", "GitHub 專案"), size=11, bold=True, anchor="w").pack(fill="x")
        self._label(left, textvariable=self._local_branch_text, fg=MUTED, size=9, anchor="w").pack(fill="x", pady=(6, 0))
        self._button(header, "同步 GitHub", self.sync, primary=True).pack(side="right")
        self._label(header, textvariable=self._sync_text, fg=MUTED, size=9, justify="right").pack(side="right", padx=18)
        tk.Frame(main, bg=LINE, height=1).pack(fill="x")
        footer = tk.Frame(main, bg=WHITE, padx=25, pady=9)
        footer.pack(side="bottom", fill="x")
        self._progress = ttk.Progressbar(footer, mode="indeterminate", length=100)
        self._progress.pack(side="right", padx=(12, 0))
        self._status_label = self._label(footer, textvariable=self._status_text, fg=MUTED, size=9, anchor="w")
        self._status_label.pack(side="left", fill="x", expand=True)
        self.page = tk.Frame(main, bg=BG, padx=26, pady=22)
        self.page.pack(fill="both", expand=True)

    def _read_local_git(self):
        try:
            result = subprocess.run(["git", "status", "--short", "--branch"], cwd=self.project_root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            lines = result.stdout.splitlines()
            branch = lines[0].removeprefix("## ").split("...")[0] if result.returncode == 0 and lines else "無法讀取"
            dirty = len(lines) > 1
        except (OSError, subprocess.SubprocessError):
            branch, dirty = "無法讀取", None
        return branch, dirty

    def _load_local_git(self):
        def read():
            self._events.put(("local", self._read_local_git()))
        threading.Thread(target=read, name="workbench-local-git", daemon=True).start()

    def _update_header(self):
        partial = bool(self.state.get("partial"))
        date = self.state.get("fetched_at") if partial else self.state.get("synced_at")
        if date:
            try:
                date = datetime.fromisoformat(date.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%m/%d %H:%M")
            except (ValueError, TypeError, AttributeError):
                date = str(date)
        label = "部分資料" if partial else ("離線快取" if self.state.get("stale") else "已同步")
        self._sync_text.set(label + (f"\n{date}（臺北）" if date else "\n尚未完成完整同步"))
        self._refresh_buttons()

    def _redact(self, text):
        for secret in self._secrets:
            if secret:
                text = text.replace(secret, "[已隱藏]")
        return text

    def _run_job(self, title, operation, callback=None):
        if self.busy:
            self._status_text.set("目前工作仍在執行，完成後再進行下一項操作。")
            return False
        self.busy = True
        self._last_error = ""
        self._status_label.configure(fg=MUTED)
        self._status_text.set(title)
        self._progress.start(12)
        self._refresh_buttons()
        def work():
            try:
                result = operation()
            except Exception as exc:
                self._events.put(("error", title, self._redact(str(exc))))
            else:
                self._events.put(("done", title, result, callback))
        threading.Thread(target=work, name="workbench-operation", daemon=True).start()
        return True

    def _poll(self):
        if self._closed:
            return
        try:
            while True:
                event = self._events.get_nowait()
                if event[0] == "local":
                    self.local_branch, self.local_dirty = event[1]
                    dirty = "有尚未提交的變更" if self.local_dirty else ("工作目錄乾淨" if self.local_dirty is not None else "工作目錄未確認")
                    self._local_branch_text.set(f"本機分支  {self.local_branch}  ·  {dirty}")
                    if self.current_page == "branches":
                        self.show_page("branches")
                    continue
                if event[0] == "log":
                    self._logs.append(self._redact(str(event[1])))
                    self._logs = self._logs[-1500:]
                    self._render_logs()
                    continue
                self.busy = False
                self._progress.stop()
                if event[0] == "error":
                    self._history_loading = False
                    self._last_error = event[2]
                    self._status_text.set(f"{event[1]}失敗：{event[2][:160]}")
                    self._status_label.configure(fg=RED)
                    self.state = self.github.snapshot()
                    self._update_header()
                    if self.current_page == "board":
                        self._render_board_content()
                    messagebox.showerror("操作未完成", f"{event[1]}\n\n{event[2]}", parent=self)
                else:
                    _, title, result, callback = event
                    self._status_text.set(f"{title}完成")
                    self._status_label.configure(fg=TEAL)
                    if callback:
                        try:
                            callback(result)
                        except Exception as exc:
                            self._status_text.set(f"畫面更新失敗：{self._redact(str(exc))}")
                            self._status_label.configure(fg=RED)
                            messagebox.showerror("畫面更新失敗", self._redact(str(exc)), parent=self)
                    self._update_header()
                self._refresh_buttons()
        except queue.Empty:
            pass
        self.after(75, self._poll)

    def _accept_state(self, state):
        previous_login = self.state.get("auth", {}).get("login")
        self.state = state if isinstance(state, dict) and "issues" in state else self.github.snapshot()
        if previous_login != self.state.get("auth", {}).get("login"):
            self._workflow_prompt = ""
            self._workflow_status.set("登入帳號已變更，請重新確認本人身分與任務後產生提示。")
        self._load_local_git()
        self.show_page(self.current_page)

    def sync(self):
        self._run_job("同步 GitHub 最新紀錄", self.github.sync, self._accept_state)

    def _refresh_history(self, fetch=False):
        def accepted(data):
            self._history_loading = False
            self._history_data = data
            if self.current_page == 'branches':
                self.show_page('branches')
        def operation():
            return read_history(self.project_root, fetch=fetch)
        if self._run_job('更新遠端提交圖' if fetch else '讀取本機提交圖', operation, accepted):
            self._history_loading = True

    def _select_branch_tab(self, notebook):
        self._branch_tab = 'graph' if notebook.index(notebook.select()) == 0 else 'table'

    def show_page(self, name):
        self.current_page = name
        self._drop_targets = []
        clear(self.page)
        for key, widget in self.nav_buttons.items():
            color = "#253f5b" if key == name else NAV
            widget.configure(bg=color)
            for child in widget.winfo_children():
                child.configure(bg=color)
        {"workflow": self._page_workflow, "board": self._page_board, "branches": self._page_branches, "environment": self._page_environment, "connection": self._page_connection}[name]()
        self._refresh_buttons()

    def _heading(self, title, subtitle):
        self._label(self.page, title, size=22, bold=True, anchor="w").pack(fill="x")
        self._label(self.page, subtitle, fg=MUTED, size=10, anchor="w").pack(fill="x", pady=(7, 18))

    def _notice(self, parent, text, *, error=False):
        frame = tk.Frame(parent, bg="#fff0ed" if error else "#e8f1fb", padx=13, pady=10)
        frame.pack(fill="x", pady=(0, 12))
        self._label(frame, text, fg=RED if error else "#315d89", size=10, justify="left", anchor="w", wraplength=1050).pack(fill="x")
        return frame

    def _page_board(self):
        self._heading("工作看板", "拖移更新進度與分派；已完成欄顯示 GitHub 關閉紀錄，工作須經驗收及 PR 合併。")
        tools = tk.Frame(self.page, bg=BG)
        tools.pack(fill="x", pady=(0, 14))
        self._label(tools, "搜尋任務", fg=MUTED, size=10).pack(side="left", padx=(0, 10))
        search = ttk.Entry(tools, textvariable=self._search, width=29)
        search.pack(side="left")
        search.bind("<KeyRelease>", lambda _: self._render_board_content())
        self._button(tools, "在 GitHub 查看任務", lambda: webbrowser.open(f"https://github.com/{self.state.get('repository', '')}/issues")).pack(side="right")
        self._board_panel = tk.Frame(self.page, bg=BG)
        self._board_panel.pack(fill="both", expand=True)
        self._render_board_content()

    def _render_board_content(self):
        if self.current_page != "board" or not hasattr(self, "_board_panel") or not self._board_panel.winfo_exists():
            return
        clear(self._board_panel)
        self._drop_targets = []
        if self.state.get("sync_error"):
            prefix = "僅顯示已取得的部分資料：" if self.state.get("partial") else "同步未完成，保留上次資料："
            self._notice(self._board_panel, prefix + str(self.state["sync_error"]), error=True)
        elif self.state.get("stale"):
            self._notice(self._board_panel, "目前顯示本機快取，請按「同步 GitHub」取得最新任務、分派與分支。")
        if not self.state.get("auth", {}).get("can_write"):
            self._notice(self._board_panel, "目前為唯讀瀏覽。要拖移分派、更新進度或建立分支，請先至「連線設定」連接有權限的 GitHub 帳號。")
        issues = self.state.get("issues", [])
        summary = tk.Frame(self._board_panel, bg=BG)
        summary.pack(fill="x", pady=(0, 13))
        for title, count, color in (("全部工作", len(issues), TEXT), ("待認領", sum(not i.get("assignees") and i.get("status") != "done" for i in issues), "#a26b19"), ("進行中", sum(i.get("status") == "in_progress" for i in issues), BLUE), ("已完成", sum(i.get("status") == "done" for i in issues), TEAL)):
            box = tk.Frame(summary, bg=WHITE, highlightbackground=LINE, highlightthickness=1, padx=15, pady=9)
            box.pack(side="left", fill="x", expand=True, padx=(0, 9))
            self._label(box, title, fg=MUTED, size=9).pack(side="left")
            self._label(box, str(count), fg=color, size=20, bold=True).pack(side="right")
        members = tk.Frame(self._board_panel, bg=BG)
        members.pack(fill="x", pady=(0, 14))
        self._label(members, "分派工作", fg=MUTED, size=10).pack(side="left", padx=(0, 10))
        people = [("", "未指派")] + [(m["login"], m.get("display_name") or m["login"]) for m in self.state.get("members", []) if m.get("assignable") and m.get("login")]
        member_tiles = tk.Frame(members, bg=BG)
        member_tiles.pack(side="left", fill="x", expand=True)
        for index, (login, label) in enumerate(people):
            owned = [i for i in issues if login in i.get("assignees", [])] if login else [i for i in issues if not i.get("assignees")]
            completed = sum(i.get("status") == "done" for i in owned)
            chip = tk.Frame(member_tiles, bg=WHITE, highlightbackground=LINE, highlightthickness=1, padx=11, pady=7)
            chip.grid(row=index // 4, column=index % 4, sticky="w", padx=(0, 7), pady=(0, 5))
            self._label(chip, f"{label}  {completed}/{len(owned)}", size=9).pack()
            self._drop_targets.append((chip, "assignee", login))
        columns = tk.Frame(self._board_panel, bg=BG)
        columns.pack(fill="both", expand=True)
        search = self._search.get().strip().lower()
        for index, (status, title) in enumerate(STATES.items()):
            columns.columnconfigure(index, weight=1, uniform="kanban")
            columns.rowconfigure(0, weight=1)
            column = tk.Frame(columns, bg="#e8edf4", highlightbackground=LINE, highlightthickness=1)
            column.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 5, 0 if index == 3 else 5))
            selected = [i for i in issues if i.get("status", "todo") == status and (not search or search in (str(i.get("number", "")) + " " + i.get("title", "") + " " + " ".join(i.get("assignees", []))).lower())]
            heading = tk.Frame(column, bg="#e8edf4", padx=13, pady=12)
            heading.pack(fill="x")
            self._label(heading, title, fg=STATE_COLORS[status], size=11, bold=True).pack(side="left")
            self._label(heading, str(len(selected)), fg=MUTED, size=10).pack(side="right")
            if status == "done":
                self._label(column, "GitHub 已關閉；驗收另核對", fg=MUTED, size=9).pack(anchor="w", padx=13)
            scroll = ScrollFrame(column, background="#e8edf4")
            scroll.pack(fill="both", expand=True)
            self._drop_targets.append((column, "status", status))
            for issue in selected:
                self._issue_card(scroll.inner, issue)
            if not selected:
                self._label(scroll.inner, "尚無工作" if issues else "同步後將顯示 GitHub 任務", fg=MUTED, size=10, wraplength=170, justify="center").pack(padx=18, pady=45)
            scroll.attach_wheel(scroll.inner)

    def _issue_card(self, parent, issue):
        card = tk.Frame(parent, bg=WHITE, highlightbackground=LINE, highlightthickness=1, padx=12, pady=12, cursor="hand2", takefocus=True)
        card.pack(fill="x", padx=8, pady=(0, 9))
        self._label(card, f"ISSUE  #{issue['number']}", fg=MUTED, size=9, anchor="w").pack(fill="x")
        title = self._label(card, issue.get("title", ""), size=11, bold=True, justify="left", anchor="w", wraplength=200)
        title.pack(fill="x", pady=(8, 12))
        card.bind("<Configure>", lambda event, label=title: label.configure(wraplength=max(110, event.width - 26)))
        assigned = "、".join(issue.get("assignees", [])) or "待認領"
        self._label(card, assigned, fg=TEAL if issue.get("assignees") else MUTED, size=9, anchor="w", wraplength=180).pack(fill="x")
        branches, prs = issue.get("branches", []), issue.get("pull_requests", [])
        self._label(card, f"分支 {len(branches)}   ·   PR {len(prs)}", fg=MUTED, size=9, anchor="w").pack(fill="x", pady=(7, 0))
        def bind(widget):
            widget.bind("<ButtonPress-1>", lambda event, item=issue, frame=card: self._drag_start(event, item, frame))
            widget.bind("<B1-Motion>", self._drag_motion)
            widget.bind("<ButtonRelease-1>", self._drag_release)
            for child in widget.winfo_children():
                bind(child)
        bind(card)
        card.bind("<Return>", lambda _: self._issue_dialog(issue))
        card.bind("<space>", lambda _: self._issue_dialog(issue))

    def _drag_start(self, event, issue, card):
        self._drag = {"x": event.x_root, "y": event.y_root, "issue": issue, "card": card, "widget": event.widget, "moved": False}
        try:
            event.widget.grab_set()
        except tk.TclError:
            pass

    def _drag_motion(self, event):
        if not self._drag or self.busy:
            return
        if not self._drag["moved"] and abs(event.x_root - self._drag["x"]) + abs(event.y_root - self._drag["y"]) < 8:
            return
        self._drag["moved"] = True
        if self._drag_ghost is None:
            ghost = self._drag_ghost = tk.Toplevel(self)
            ghost.overrideredirect(True)
            ghost.attributes("-topmost", True)
            self._label(ghost, f"移動 Issue #{self._drag['issue']['number']}", bg=NAV, fg=WHITE, size=10, padx=15, pady=10).pack()
        self._drag_ghost.geometry(f"+{event.x_root + 16}+{event.y_root + 12}")
        for target, _, _ in self._drop_targets:
            try:
                inside = self._inside(target, event.x_root, event.y_root)
                target.configure(highlightbackground=BLUE if inside else LINE)
            except tk.TclError:
                pass

    @staticmethod
    def _inside(widget, x, y):
        return widget.winfo_ismapped() and widget.winfo_rootx() <= x <= widget.winfo_rootx() + widget.winfo_width() and widget.winfo_rooty() <= y <= widget.winfo_rooty() + widget.winfo_height()

    def _drag_release(self, event):
        drag, self._drag = self._drag, None
        if not drag:
            return
        try:
            drag["widget"].grab_release()
        except tk.TclError:
            pass
        if self._drag_ghost:
            self._drag_ghost.destroy()
            self._drag_ghost = None
        targets = list(self._drop_targets)
        for widget, _, _ in targets:
            try:
                widget.configure(highlightbackground=LINE)
            except tk.TclError:
                pass
        if self.busy:
            return
        if not drag["moved"]:
            self._issue_dialog(drag["issue"])
            return
        for widget, kind, value in targets:
            if self._inside(widget, event.x_root, event.y_root):
                issue = drag["issue"]
                if kind == "status" and issue.get("status") != value:
                    self._change_issue(issue, status=value)
                elif kind == "assignee" and issue.get("assignees", []) != ([value] if value else []):
                    self._change_issue(issue, assignee=value)
                break

    def _change_issue(self, issue, *, status=None, assignee=None, dialog=None):
        if status == "done":
            messagebox.showinfo("先提交審查", "請使用「開始這次工作 → 交給同學審查」。驗收與 PR 合併後再由 GitHub 更新完成狀態；拖移不會關閉任務。", parent=dialog or self)
            return
        if not self.state.get("auth", {}).get("can_write"):
            messagebox.showinfo("需要 GitHub 寫入權限", "請至連線設定，連接具有 Issues 與 Contents 寫入權限的 GitHub 帳號。", parent=dialog or self)
            return
        def update():
            self.github.update_issue(issue["number"], status=status, assignee=assignee, expected_updated_at=issue.get("updated_at"))
            return self.github.snapshot()
        def accepted(state):
            if dialog and dialog.winfo_exists():
                dialog.destroy()
            self._accept_state(state)
        self._run_job(f"更新 Issue #{issue['number']} 的分派與進度", update, accepted)

    def _issue_dialog(self, issue):
        dialog = tk.Toplevel(self)
        dialog.title(f"Issue #{issue['number']} · 工作詳情")
        dialog.geometry("850x740")
        dialog.minsize(720, 650)
        dialog.configure(bg=BG)
        dialog.transient(self)
        outer = tk.Frame(dialog, bg=BG, padx=24, pady=20)
        outer.pack(fill="both", expand=True)
        self._label(outer, f"ISSUE #{issue['number']}", fg=BLUE, size=10, bold=True).pack(anchor="w")
        self._label(outer, issue.get("title", ""), size=17, bold=True, wraplength=770, justify="left").pack(anchor="w", pady=(8, 15))
        form = tk.Frame(outer, bg=BG)
        form.pack(fill="x")
        self._label(form, "工作進度", fg=MUTED, size=10).grid(row=0, column=0, sticky="w")
        status = tk.StringVar(value=STATES.get(issue.get("status"), "待辦"))
        ttk.Combobox(form, textvariable=status, values=[v for k, v in STATES.items() if k != "done"], state="readonly", width=15).grid(row=1, column=0, sticky="w", pady=(5, 12))
        self._label(form, "主要負責人", fg=MUTED, size=10).grid(row=0, column=1, padx=(20, 0), sticky="w")
        people = ["未指派"] + [m["login"] for m in self.state.get("members", []) if m.get("assignable") and m.get("login")]
        initial = next(iter(issue.get("assignees", [])), "未指派")
        if initial not in people:
            people.append(initial)
        assignee = tk.StringVar(value=initial)
        ttk.Combobox(form, textvariable=assignee, values=people, state="readonly", width=28).grid(row=1, column=1, sticky="w", padx=(20, 0), pady=(5, 12))
        def apply():
            picked = next(key for key, label in STATES.items() if label == status.get())
            if picked == "done":
                picked = None  # Allow assignment changes on an already closed issue.
            chosen = "" if assignee.get() == "未指派" else assignee.get()
            self._change_issue(issue, status=picked, assignee=chosen, dialog=dialog)
        actions = tk.Frame(outer, bg=BG)
        actions.pack(fill="x", pady=(0, 12))
        self._button(actions, "套用分派與進度", apply, primary=True, auth=True).pack(side="left")
        self._button(actions, "建立工作分支", lambda: self._create_branch(issue, dialog), auth=True).pack(side="left", padx=8)
        ttk.Button(actions, text="在 GitHub 開啟", command=lambda: webbrowser.open(issue.get("url") or f"https://github.com/{self.state['repository']}/issues/{issue['number']}")).pack(side="right")
        self._label(outer, "更新進度會確認登入者的個人遠端分支；「等待審查」標籤不代表已建立 PR。", fg=MUTED, size=9, anchor="w").pack(fill="x", pady=(0, 12))
        description = tk.Text(outer, height=10, wrap="word", bg=WHITE, fg=TEXT, relief="flat", padx=14, pady=12, font=(FONT, 10), highlightthickness=1, highlightbackground=LINE)
        description.insert("1.0", issue.get("body") or "此 Issue 尚未提供工作說明。")
        description.configure(state="disabled")
        description.pack(fill="both", expand=True)
        self._label(outer, "工作分支與 Pull Requests", size=11, bold=True).pack(anchor="w", pady=(16, 8))
        links = tk.Frame(outer, bg=BG)
        links.pack(fill="x")
        branches = issue.get("branches", [])
        if not branches:
            self._label(links, "尚無對應分支", fg=MUTED, size=10).pack(anchor="w")
        for branch in branches[:4]:
            row = tk.Frame(links, bg=BG)
            row.pack(fill="x", pady=2)
            self._label(row, branch["name"], fg=BLUE, size=10).pack(side="left")
            ttk.Button(row, text="複製切換指令", command=lambda b=branch: self._copy_checkout(b["name"])).pack(side="right")
        for pr in issue.get("pull_requests", [])[:3]:
            link = self._label(links, f"PR #{pr['number']}  {pr.get('title', '')}  ·  {self._pr_label(pr)}", fg=BLUE, size=10, cursor="hand2")
            link.pack(anchor="w", pady=4)
            link.bind("<Button-1>", lambda _event, item=pr: webbrowser.open(item["url"]))

    def _create_branch(self, issue, dialog=None):
        def operation():
            branch = self.github.create_branch(issue["number"])
            return {"branch": branch, "state": self.github.snapshot()}
        def accepted(result):
            if dialog and dialog.winfo_exists():
                dialog.destroy()
            self._accept_state(result["state"])
            self._workflow_issue.set(str(issue["number"]))
            self._workflow_prompt = ""
            self.show_page("workflow")
            self._workflow_status.set("已建立遠端分支。請明確選擇自己的 member ID，按「準備我的本機分支」後再開工。")
        self._run_job(f"建立 Issue #{issue['number']} 工作分支", operation, accepted)

    def _page_branches(self):
        self._heading("分支追蹤", "每項開發工作使用自己的 feature 分支；遠端分支與本機工作目錄分開呈現。")
        self._notice(self.page, f"本機：{self.local_branch}  ·  {'有未提交變更' if self.local_dirty else '工作目錄乾淨'}")
        notebook = ttk.Notebook(self.page)
        notebook.pack(fill='both', expand=True)
        graph_page = tk.Frame(notebook, bg=BG)
        table_page = tk.Frame(notebook, bg=BG)
        notebook.add(graph_page, text='提交分支圖')
        notebook.add(table_page, text='工作分支與 PR')
        if self.state.get('stale'):
            self._notice(table_page, '目前為快取資料。同步 GitHub 後可更新遠端分支與 PR 狀態。')
        toolbar = tk.Frame(graph_page, bg=BG)
        toolbar.pack(fill='x', pady=8)
        self._button(toolbar, '讀取本機提交圖', self._refresh_history).pack(side='left')
        self._button(toolbar, '更新遠端提交圖', lambda: self._refresh_history(fetch=True), primary=True).pack(side='left', padx=8)
        self._label(toolbar, '圓點＝提交　空心＝合併　線條＝父提交關係', fg=MUTED, size=9).pack(side='left', padx=8)
        data = self._history_data or {}
        note = data.get('warning') or ('尚未讀取 Git 歷史。' if not self._history_data else
                ('遠端已更新' if data.get('fetched') else '本機已知歷史；需要最新遠端資料時請更新遠端提交圖'))
        if data.get('possibly_truncated') or data.get('shallow'):
            note += '；目前僅顯示部分歷史，圖底虛線表示未載入的父提交。'
        self._label(graph_page, note, fg=MUTED, size=9, anchor='w').pack(fill='x', pady=(0, 6))
        self._history_view = HistoryView(graph_page)
        self._history_view.pack(fill='both', expand=True)
        self._history_view.display(data)
        notebook.select(0 if self._branch_tab == 'graph' else 1)
        notebook.bind('<<NotebookTabChanged>>', lambda _: self._select_branch_tab(notebook))
        if self._auto_history and self._history_data is None and not self._history_loading and not self.busy:
            self.after_idle(self._refresh_history)
        columns = ("name", "issue", "assignee", "pr", "sha")
        table_frame = tk.Frame(table_page, bg=BG)
        table_frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for key, text, width in (("name", "遠端分支", 330), ("issue", "關聯工作", 90), ("assignee", "負責人", 150), ("pr", "Pull Request", 160), ("sha", "Commit", 95)):
            tree.heading(key, text=text)
            tree.column(key, width=width, minwidth=70, stretch=key in ("name", "assignee", "pr"))
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        branches = self.state.get("branches", [])
        issues = {i["number"]: i for i in self.state.get("issues", [])}
        for index, branch in enumerate(branches):
            number = branch.get("issue_number")
            issue = issues.get(number, {})
            prs = [p for p in self.state.get("pull_requests", []) if p.get("head") == branch["name"]]
            tree.insert("", "end", iid=str(index), values=(branch["name"], f"#{number}" if number else "主線／未關聯", "、".join(issue.get("assignees", [])) or "—", ", ".join(f"#{p['number']} {self._pr_label(p)}" for p in prs) or "—", str(branch.get("sha", ""))[:8]))
        if not branches:
            self._notice(table_page, "尚無遠端分支資料，請先同步 GitHub。")
        actions = tk.Frame(table_page, bg=BG)
        actions.pack(fill="x", pady=(15, 0))
        def selected():
            selection = tree.selection()
            return branches[int(selection[0])] if selection else None
        def copy():
            branch = selected()
            if branch:
                self._copy_checkout(branch["name"])
            else:
                messagebox.showinfo("選擇分支", "請先從清單選擇要開發的分支。", parent=self)
        ttk.Button(actions, text="複製分支切換指令", command=copy).pack(side="left")
        ttk.Button(actions, text="在 GitHub 開啟", command=lambda: webbrowser.open(selected().get("url") or f"https://github.com/{self.state['repository']}/branches") if selected() else None).pack(side="left", padx=10)
        self._label(actions, "先處理本機未提交變更，再於終端機執行指令。", fg=MUTED, size=9).pack(side="right")

    @staticmethod
    def _pr_label(pr):
        return "已合併" if pr.get("merged") or pr.get("merged_at") else ("待審查" if pr.get("state") == "open" else "已關閉")

    def _copy_checkout(self, branch):
        # Copy only. GitHub branch names come from validated service data.
        quoted = "'origin/" + str(branch).replace("'", "''") + "'"
        text = f"git fetch origin\ngit switch --track -- {quoted}"
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("已複製分支切換指令", f"{text}\n\n本工具沒有切換本機分支。若本機已有同名分支，請使用 git switch 切換既有分支。", parent=self)

    def _page_environment(self):
        self._heading("環境管理", "建立獨立虛擬環境，查看已安裝套件、模型與實際路徑。安裝不影響全域 Python。")
        body = tk.Frame(self.page, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=305)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=BG, width=305)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 17))
        left.grid_propagate(False)
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        setup = tk.Frame(left, bg=WHITE, padx=14, pady=12, highlightbackground=LINE, highlightthickness=1)
        setup.pack(fill="x", pady=(0, 12))
        self._label(setup, "建立開發環境", size=12, bold=True).pack(anchor="w", pady=(0, 12))
        self._label(setup, "環境名稱", fg=MUTED, size=9).pack(anchor="w")
        ttk.Entry(setup, textvariable=self._env_name).pack(fill="x", pady=(4, 10))
        self._label(setup, "安裝清單", fg=MUTED, size=9).pack(anchor="w")
        profiles = self.env_catalog.get("profiles", [])
        self._profile_ids = {f"{p.get('title', p['id'])} · {p['id']}": p["id"] for p in profiles}
        if self._profile_name.get() not in self._profile_ids:
            self._profile_name.set(next(iter(self._profile_ids), ""))
        combo = ttk.Combobox(setup, textvariable=self._profile_name, values=list(self._profile_ids), state="readonly", width=20)
        combo.pack(fill="x", pady=(4, 9))
        combo.bind("<<ComboboxSelected>>", lambda _: self._update_profile_description())
        ttk.Checkbutton(setup, text="一併下載清單內模型", variable=self._download_models).pack(anchor="w", pady=(0, 9))
        self._button(setup, "一鍵建立／更新", self._setup_environment, primary=True).pack(fill="x")
        self._profile_description = self._label(setup, "", fg=MUTED, size=9, anchor="nw", wraplength=260, justify="left", height=3)
        self._profile_description.pack(fill="x", pady=(10, 0))
        self._update_profile_description()
        bar = tk.Frame(left, bg=BG)
        bar.pack(fill="x", pady=(0, 8))
        self._label(bar, "本機環境", size=11, bold=True).pack(side="left")
        self._button(bar, "重新讀取", self.refresh_environments).pack(side="right")
        frame = tk.Frame(left, bg=BG)
        frame.pack(fill="both", expand=True)
        self._env_tree = ttk.Treeview(frame, columns=("name", "status", "version"), show="headings", height=3, selectmode="browse")
        for key, title, width in (("name", "名稱", 111), ("status", "狀態", 74), ("version", "Python", 82)):
            self._env_tree.heading(key, text=title)
            self._env_tree.column(key, width=width, minwidth=60, stretch=key == "name")
        env_scroll = ttk.Scrollbar(frame, orient="vertical", command=self._env_tree.yview)
        self._env_tree.configure(yscrollcommand=env_scroll.set)
        env_scroll.pack(side="right", fill="y")
        self._env_tree.pack(fill="both", expand=True)
        self._env_tree.bind("<<TreeviewSelect>>", self._select_environment)
        detail_header = tk.Frame(right, bg=BG)
        detail_header.pack(fill="x", pady=(0, 6))
        self._label(detail_header, "環境詳細資料", size=12, bold=True).pack(side="left")
        self._activate_button = ttk.Button(detail_header, text="複製啟用指令", command=self._copy_activation, state="disabled")
        self._activate_button.pack(side="right")
        self._use_environment_button = ttk.Button(detail_header, text="交給 Codex 使用", command=self._use_workflow_environment, state="disabled")
        self._use_environment_button.pack(side="right", padx=6)
        self._env_detail_text = tk.StringVar()
        detail_note = self._label(right, textvariable=self._env_detail_text, fg=MUTED, size=9, wraplength=580, justify="left", anchor="w")
        detail_note.pack(fill="x", pady=(0, 9))
        detail_note.bind("<Configure>", lambda event: detail_note.configure(wraplength=max(200, event.width)))
        self._env_path_text = tk.StringVar()
        paths = ttk.Entry(right, textvariable=self._env_path_text, state="readonly")
        paths.pack(fill="x", pady=(0, 6))
        self._python_path_text = tk.StringVar()
        ttk.Entry(right, textvariable=self._python_path_text, state="readonly").pack(fill="x", pady=(0, 12))
        notebook = ttk.Notebook(right)
        notebook.pack(fill="both", expand=True)
        packages = tk.Frame(notebook, bg=WHITE)
        models = tk.Frame(notebook, bg=WHITE)
        logs = tk.Frame(notebook, bg=WHITE)
        notebook.add(packages, text="已安裝套件")
        notebook.add(models, text="模型檔案")
        notebook.add(logs, text="作業紀錄")
        self._environment_notebook = notebook
        self._log_tab = logs
        self._packages_tree = ttk.Treeview(packages, columns=("name", "version"), show="headings")
        self._packages_tree.heading("name", text="套件名稱")
        self._packages_tree.heading("version", text="已安裝版本")
        self._packages_tree.column("name", minwidth=120, width=250, stretch=True)
        self._packages_tree.column("version", minwidth=90, width=140, stretch=True)
        package_scroll = ttk.Scrollbar(packages, orient="vertical", command=self._packages_tree.yview)
        self._packages_tree.configure(yscrollcommand=package_scroll.set)
        package_scroll.pack(side="right", fill="y")
        self._packages_tree.pack(fill="both", expand=True)
        self._models_frame = tk.Frame(models, bg=WHITE, padx=15, pady=13)
        self._models_frame.pack(fill="both", expand=True)
        self._log_widget = tk.Text(logs, wrap="word", bg="#17283e", fg="#d5e5f2", font=("Consolas", 10), relief="flat", padx=14, pady=12, state="disabled")
        self._log_widget.pack(fill="both", expand=True)
        self._render_logs()
        self._render_environments()
        if not self._env_loaded and not self.busy:
            self.after_idle(self.refresh_environments)

    def _update_profile_description(self):
        selected = self._profile_ids.get(self._profile_name.get())
        profile = next((p for p in self.env_catalog.get("profiles", []) if p["id"] == selected), {})
        packages = ", ".join(profile.get("packages", [])) or "不需額外套件"
        models = ", ".join(profile.get("models", [])) or "無模型"
        self._profile_description.configure(text=f"套件：{packages}\n模型：{models}")

    def _setup_environment(self):
        name = self._env_name.get().strip()
        profile = self._profile_ids.get(self._profile_name.get(), "base")
        models = self._download_models.get()
        self._environment_notebook.select(self._log_tab)
        def setup():
            result = self.environment.setup(name, profile=profile, download_models=models, progress=lambda line: self._events.put(("log", line)))
            return {"environment": result, "environments": self.environment.list_environments(), "catalog": self.environment.catalog()}
        def accepted(result):
            self.selected_environment = result["environment"].get("name", name)
            self._accept_environments(result)
        self._run_job(f"建立／更新環境 {name}", setup, accepted)

    def refresh_environments(self):
        def operation():
            return {"environments": self.environment.list_environments(), "catalog": self.environment.catalog()}
        self._run_job("讀取本機虛擬環境與已安裝套件", operation, self._accept_environments)

    def _accept_environments(self, rows):
        if isinstance(rows, dict):
            self.environments = rows["environments"]
            self.env_catalog = rows.get("catalog", self.env_catalog)
        else:
            self.environments = rows
        self._env_loaded = True
        if self.current_page == "environment":
            self._render_environments()

    def _render_environments(self):
        if self.current_page != "environment" or not hasattr(self, "_env_tree") or not self._env_tree.winfo_exists():
            return
        self._env_tree.delete(*self._env_tree.get_children())
        statuses = {"ready": "可使用", "missing": "尚未建立", "invalid": "需要修復", "unmanaged": "未納管", "installing": "安裝中", "failed": "安裝失敗"}
        for index, env in enumerate(self.environments):
            self._env_tree.insert("", "end", iid=str(index), values=(env.get("name"), statuses.get(env.get("status"), env.get("status", "已建立")), env.get("python_version") or "—"))
        if self.environments:
            selected = next((i for i, e in enumerate(self.environments) if e.get("name") == self.selected_environment), 0)
            self.selected_environment = self.environments[selected].get("name")
            self._env_tree.selection_set(str(selected))
            self._env_tree.focus(str(selected))
            self._render_environment_details(self.environments[selected])
        else:
            self._render_environment_details(None)

    def _select_environment(self, _event=None):
        selected = self._env_tree.selection()
        if selected:
            row = self.environments[int(selected[0])]
            self.selected_environment = row.get("name")
            self._render_environment_details(row)

    def _render_environment_details(self, env):
        self._packages_tree.delete(*self._packages_tree.get_children())
        clear(self._models_frame)
        self._env_detail_text.set(("環境訊息：" + str(env["error"])) if env and env.get("error") else ("套件清單來自此環境的 pip list；選取另一個環境可查看其實際版本。" if env else "尚無本機虛擬環境，請先建立環境。"))
        self._env_path_text.set("環境路徑：" + (str(env.get("path", "")) if env else str(self.project_root / ".venvs") + "（尚無環境）"))
        self._python_path_text.set("Python 路徑：" + (str(env.get("python_path", "")) if env else "建立環境後顯示"))
        self._activation_command = str(env.get("activate_command") or "") if env else ""
        self._activate_button.configure(state="normal" if self._activation_command else "disabled")
        self._use_environment_button.configure(state="normal" if env and env.get("status") == "ready" and not env.get("error") else "disabled")
        if env:
            for package in env.get("packages", []):
                self._packages_tree.insert("", "end", values=(package.get("name", ""), package.get("version", "")))
        downloaded = {m["id"]: m for m in (env or {}).get("models", [])}
        for model in self.env_catalog.get("models", []):
            info = downloaded.get(model["id"], model)
            row = tk.Frame(self._models_frame, bg=WHITE)
            row.pack(fill="x", pady=(0, 13))
            state = "已下載 · SHA-256 已驗證" if info.get("downloaded") and info.get("verified") else ("檔案需重新檢查" if info.get("downloaded") else "尚未下載")
            self._label(row, f"{model.get('title', model['id'])}  ·  {state}", fg=TEAL if info.get("verified") else TEXT, size=10, bold=True).pack(anchor="w")
            path = str(info.get("path") or self.project_root / ".models" / model["id"])
            entry = ttk.Entry(row)
            entry.insert(0, path)
            entry.configure(state="readonly")
            entry.pack(side="left", fill="x", expand=True, pady=(7, 0))
            self._button(row, "下載／重新驗證", lambda mid=model["id"]: self._download_model(mid)).pack(side="right", padx=(8, 0), pady=(7, 0))
        if not self.env_catalog.get("models"):
            self._label(self._models_frame, "尚未設定模型下載清單。", fg=MUTED).pack(anchor="w")
        self._label(self._models_frame, "姿態套件與模型目前為選配，下載不表示已完成系統技術選型。", fg=MUTED, size=9, anchor="w").pack(fill="x", pady=(8, 0))

    def _use_workflow_environment(self):
        if not self.selected_environment:
            return
        self._workflow_environment.set(self.selected_environment)
        self._workflow_prompt = ""
        self.show_page("workflow")
        self._workflow_status.set("已選擇環境。請選擇入口；產生提示時會重新驗證 Python，並交由 Codex 使用完整路徑執行。")

    def _copy_activation(self):
        command = getattr(self, "_activation_command", "")
        if not command:
            return
        self.clipboard_clear()
        self.clipboard_append(command)
        self._status_text.set("已複製所選環境的啟用指令；請在終端機貼上執行。")

    def _download_model(self, model_id):
        self._environment_notebook.select(self._log_tab)
        def operation():
            result = self.environment.download_model(model_id, progress=lambda line: self._events.put(("log", line)))
            return {"model": result, "environments": self.environment.list_environments(), "catalog": self.environment.catalog()}
        self._run_job("下載並驗證選配模型", operation, self._accept_environments)

    def _render_logs(self):
        if self.current_page == "environment" and hasattr(self, "_log_widget") and self._log_widget.winfo_exists():
            self._log_widget.configure(state="normal")
            self._log_widget.delete("1.0", "end")
            self._log_widget.insert("end", "\n".join(self._logs) if self._logs else "尚無安裝作業。執行建立環境或下載模型後，這裡會顯示實際進度。")
            self._log_widget.see("end")
            self._log_widget.configure(state="disabled")

    def _page_connection(self):
        self._heading("連線設定", "公開儲存庫可直接同步；分派、更新進度與建立分支需要自己的 GitHub 存取權限。")
        auth = self.state.get("auth", {})
        self._notice(self.page, (f"已連接：{auth.get('login') or 'GitHub'}  ·  來源：{auth.get('source') or '個人憑證'}  ·  {'可更新工作' if auth.get('can_write') else '唯讀權限'}") if auth.get("authenticated") else "尚未連接 GitHub 帳號，目前可唯讀同步公開資料。")
        panel = tk.Frame(self.page, bg=WHITE, padx=24, pady=22, highlightbackground=LINE, highlightthickness=1)
        panel.pack(fill="x")
        self._label(panel, "使用 GitHub 個人存取權杖", size=13, bold=True).pack(anchor="w")
        self._label(panel, "選擇此儲存庫，授予 Issues 與 Contents 讀寫權限；權杖只保留於本次程式記憶體。", fg=MUTED, size=10, wraplength=850, justify="left").pack(anchor="w", pady=(8, 16))
        token = tk.StringVar()
        entry = ttk.Entry(panel, textvariable=token, show="●", width=60)
        entry.pack(anchor="w", fill="x", pady=(0, 16))
        buttons = tk.Frame(panel, bg=WHITE)
        buttons.pack(fill="x")
        def connect():
            value = token.get().strip()
            if not value:
                messagebox.showinfo("尚未輸入權杖", "請輸入自己的 GitHub 個人存取權杖，或選擇使用本機 Git 登入。", parent=self)
                return
            self._secrets.add(value)
            token.set("")
            self._run_job("驗證 GitHub 帳號", lambda: self.github.connect(value), self._accept_state)
        self._button(buttons, "連接 GitHub", connect, primary=True).pack(side="left")
        self._button(buttons, "使用本機 Git 登入", lambda: self._run_job("讀取本機 Git 認證", self.github.use_git_credentials, self._accept_state)).pack(side="left", padx=10)
        self._button(buttons, "清除本次連線", lambda: self._run_job("清除本次 GitHub 連線", lambda: self.github.connect(""), self._accept_state)).pack(side="left")
        self._notice(self.page, "同步只更新 GitHub 資料；請在「開始這次工作」準備個人本機分支。登入帳號與 member ID 必須由本人確認。")
        info = tk.Frame(self.page, bg=BG)
        info.pack(fill="x", pady=15)
        self._label(info, "目前專案位置", size=11, bold=True).pack(anchor="w")
        location = ttk.Entry(info)
        location.insert(0, str(self.project_root))
        location.configure(state="readonly")
        location.pack(fill="x", pady=(8, 18))
        self._label(info, "組員身分以 GitHub 實際可指派帳號為準；團隊名單與正式分工仍需組員確認。", fg=MUTED, size=10, wraplength=1000, justify="left").pack(anchor="w")

    def _open_local(self, relative):
        path = self.project_root / relative
        if not path.is_file():
            messagebox.showinfo("找不到文件", f"專案內尚無 {relative}", parent=self)
            return
        if path.suffix.lower() in {".html", ".htm"}:
            webbrowser.open(path.as_uri())
        elif os.name == "nt":
            os.startfile(str(path))
        else:
            webbrowser.open(path.as_uri())

    def _close(self):
        if self.busy and not messagebox.askyesno("工作仍在執行", "背景操作尚未完成。關閉程式可能中斷下載或安裝，確定離開？", parent=self):
            return
        self._closed = True
        self.destroy()
