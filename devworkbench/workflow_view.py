"""Guided Tk entry points; operations run through the workbench worker queue."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk


INTENTS = (("start", "我要開始", "核對任務並準備開發"),
           ("resume", "繼續上次工作", "查閱 Git 紀錄並接續進度"),
           ("test", "幫我執行與測試", "使用指定環境驗證"),
           ("review", "交給同學審查", "整理驗證、紀錄與 PR"))


class WorkflowView:
    def _init_workflow(self):
        self._workflow_error = ""
        try:
            selection = self.workflow.load_selection()
        except (ValueError, OSError) as exc:
            selection = {}
            self._workflow_error = str(exc)
        self._workflow_member = tk.StringVar(value=selection.get("member", ""))
        self._workflow_issue = tk.StringVar(value=str(selection.get("issue", "")))
        self._workflow_environment = tk.StringVar(value=selection.get("environment") or "")
        self._workflow_prompt = ""
        self._workflow_prompt_context = None
        self._workflow_snapshot = {}
        self._workflow_status = tk.StringVar(value="請先選擇自己的身分與任務，再檢查本機狀態。")

    def _page_workflow(self):
        self._heading("開始這次工作", "選擇自己的任務，將完整提示貼給 Codex，用自然語言接續開發。")
        first = tk.Frame(self.page, bg="#e8f1fb", padx=14, pady=10)
        first.pack(fill="x", pady=(0, 12))
        self._label(first, "第一次使用？先完成安裝、取得專案與登入。", size=10, fg="#315d89").pack(side="left")
        ttk.Button(first, text="第一次使用指南", command=lambda: self._open_local("docs/GETTING_STARTED.html")).pack(side="right")
        if self._workflow_error:
            self._notice(self.page, self._workflow_error, error=True)
        form = tk.Frame(self.page, bg="#ffffff", padx=15, pady=12)
        form.pack(fill="x")
        for col in range(3):
            form.columnconfigure(col, weight=1, uniform="selection")
        fields = (("我是誰（member ID）", self._workflow_member),
                  ("這次的 Issue 編號", self._workflow_issue),
                  ("使用環境（可稍後指定）", self._workflow_environment))
        try:
            members = [m["id"] for m in self.workflow.members()]
        except (ValueError, OSError) as exc:
            members = []
            self._workflow_status.set(str(exc))
        choices = (members, [str(i["number"]) for i in self.state.get("issues", [])],
                   [""] + [e["name"] for e in self.environments])
        for col, ((label, variable), values) in enumerate(zip(fields, choices)):
            self._label(form, label, fg="#68798e", size=9).grid(row=0, column=col, sticky="w", padx=5)
            combo = ttk.Combobox(form, textvariable=variable, values=values,
                                 state="readonly" if col == 0 else "normal", width=22)
            combo.grid(row=1, column=col, sticky="ew", padx=5, pady=(5, 8))
            combo.bind("<<ComboboxSelected>>", self._workflow_selection_changed)
            if col != 0:
                combo.bind("<KeyRelease>", self._workflow_selection_changed)
        self._workflow_task_label = self._label(form, "", fg="#315d89", size=9, anchor="w", justify="left", wraplength=850)
        self._workflow_task_label.grid(row=2, column=0, columnspan=3, sticky="ew", padx=5)
        self._update_workflow_task_label()
        status = tk.Frame(self.page, bg="#ffffff", padx=15, pady=10)
        status.pack(fill="x", pady=10)
        self._label(status, textvariable=self._workflow_status, size=10, anchor="w", justify="left", wraplength=860).pack(fill="x")
        actions = tk.Frame(status, bg="#ffffff")
        actions.pack(fill="x", pady=(8, 0))
        self._button(actions, "檢查本機狀態", self._refresh_workflow).pack(side="left")
        self._button(actions, "準備我的本機分支", self._prepare_workflow).pack(side="left", padx=8)
        ttk.Button(actions, text="建立／查看環境", command=lambda: self.show_page("environment")).pack(side="right")
        intents = tk.Frame(self.page, bg="#f2f5f9")
        intents.pack(fill="x", pady=(0, 10))
        for col, (intent, title, help_text) in enumerate(INTENTS):
            intents.columnconfigure(col, weight=1, uniform="intent")
            button = self._button(intents, title, lambda i=intent: self._generate_workflow_prompt(i), primary=col == 0)
            button.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 5, 0))
            self._label(intents, help_text, fg="#68798e", size=9).grid(row=1, column=col, sticky="w", pady=(4, 0), padx=5)
        bar = tk.Frame(self.page, bg="#f2f5f9")
        bar.pack(fill="x", pady=(0, 6))
        self._label(bar, "給 Codex 的提示", size=11, bold=True).pack(side="left")
        self._copy_workflow_button = ttk.Button(bar, text="複製提示，貼給 Codex", command=self._copy_workflow_prompt,
                                                state="normal" if self._workflow_prompt else "disabled")
        self._copy_workflow_button.pack(side="right")
        self._label(self.page, "產生提示後請貼給 Codex；工作台不會自動執行 AI、送出 PR 或保存聊天。", fg="#68798e", size=9, anchor="w").pack(fill="x", pady=(0, 6))
        area = tk.Frame(self.page, bg="#ffffff")
        area.pack(fill="both", expand=True)
        self._workflow_prompt_widget = tk.Text(area, wrap="word", height=6, relief="flat", padx=12, pady=10,
                                               font=("Microsoft JhengHei UI", 10))
        scroll = ttk.Scrollbar(area, command=self._workflow_prompt_widget.yview)
        scroll.pack(side="right", fill="y")
        self._workflow_prompt_widget.configure(yscrollcommand=scroll.set)
        self._workflow_prompt_widget.pack(side="left", fill="both", expand=True)
        self._render_workflow_prompt()

    def _update_workflow_task_label(self):
        issue = next((i for i in self.state.get("issues", []) if str(i["number"]) == self._workflow_issue.get().strip()), None)
        text = issue.get("title", "") if issue else "可輸入指定 Issue 編號；同步 GitHub 後會顯示任務完整名稱。"
        self._workflow_task_label.configure(text=text)

    def _workflow_selection_changed(self, _event=None):
        # An old prompt must never remain copyable under a different identity/task.
        self._workflow_prompt = ""
        self._workflow_status.set("選擇已變更，請重新檢查狀態並產生提示。")
        self._update_workflow_task_label()
        self._render_workflow_prompt()

    def _workflow_values(self):
        member = self._workflow_member.get().strip()
        number = self._workflow_issue.get().strip().removeprefix("#")
        if not member or not number.isascii() or not number.isdecimal() or int(number) < 1:
            raise ValueError("請明確選擇自己的 member ID，並輸入有效的 Issue 編號。")
        selected = next((m for m in self.workflow.members() if m["id"] == member), {})
        login = self.state.get("auth", {}).get("login")
        if login and selected.get("github", "").lower() != login.lower():
            raise ValueError("選擇的組員與目前 GitHub 登入帳號不同，請確認本人身分或至連線設定切換帳號。")
        environment = self._workflow_environment.get().strip() or None
        return member, int(number), environment

    def _refresh_workflow(self):
        self._run_job("檢查本機工作狀態", self.workflow.inspect, self._accept_workflow_status)

    def _accept_workflow_status(self, snapshot):
        self._workflow_snapshot = snapshot
        labels = {"not_pushed": "尚未設定上傳分支", "pending_push": "有提交尚未上傳",
                  "diverged": "本機與遠端各有更新，請 Codex 協助整合", "behind": "遠端追蹤資料有較新提交",
                  "synced": "與上次取得的遠端追蹤資料一致", "unknown": "上傳狀態未確認"}
        dirty = "有修改尚未提交" if snapshot.get("dirty") else ("工作目錄乾淨" if snapshot.get("dirty") is False else "檔案狀態未確認")
        next_step = "下一步：請 Codex 先保存並確認現有修改。" if snapshot.get("dirty") else "下一步：選擇下方入口，將提示貼給 Codex。"
        text = (f"本機分支：{snapshot.get('branch') or '尚未確認'}　·　{dirty}\n"
                f"上傳：{labels.get(snapshot.get('upload_status'), '狀態未確認')}（依本機已知資料）\n{next_step}")
        if snapshot.get("error"):
            text += "\n" + snapshot["error"]
        self._workflow_status.set(text)
        self._load_local_git()

    def _prepare_workflow(self):
        try:
            member, issue, environment = self._workflow_values()
        except ValueError as exc:
            messagebox.showinfo("先選擇這次工作", str(exc), parent=self)
            return
        def operation():
            self.workflow.save_selection(member, issue, environment)
            return self.workflow.prepare_local_branch(issue, member)
        def accepted(snapshot):
            self._accept_workflow_status(snapshot)
            if (self._workflow_member.get().strip(), self._workflow_issue.get().strip().removeprefix("#")) != (member, str(issue)):
                self._workflow_status.set(self._workflow_status.get() + f"\n剛才準備的是 {member} 的 Issue #{issue}；目前選擇已變更，請重新準備。")
        self._run_job("準備個人本機分支", operation, accepted)

    def _generate_workflow_prompt(self, intent):
        try:
            member, issue, environment = self._workflow_values()
        except ValueError as exc:
            messagebox.showinfo("先選擇這次工作", str(exc), parent=self)
            return
        # Clear a previous valid prompt before checking a newly chosen environment.
        self._workflow_prompt = ""
        self._render_workflow_prompt()
        def operation():
            prompt = self.workflow.build_prompt(intent, member, issue, environment)
            self.workflow.save_selection(member, issue, environment)
            return prompt
        def accepted(prompt):
            if (self._workflow_member.get().strip(), self._workflow_issue.get().strip().removeprefix("#"),
                    self._workflow_environment.get().strip() or None) != (member, str(issue), environment):
                self._status_text.set("選擇已變更，請重新產生提示。")
                return
            self._workflow_prompt = prompt
            self._workflow_prompt_context = (member, issue, environment)
            self._render_workflow_prompt()
        self._run_job("準備給 Codex 的提示", operation, accepted)

    def _render_workflow_prompt(self):
        widget = getattr(self, "_workflow_prompt_widget", None)
        if not widget or not widget.winfo_exists():
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", self._workflow_prompt or "選擇身分、任務與環境後，按上方入口產生提示。")
        widget.configure(state="disabled")
        self._copy_workflow_button.configure(state="normal" if self._workflow_prompt else "disabled")

    def _copy_workflow_prompt(self):
        if self._workflow_prompt:
            try:
                if self._workflow_values() != self._workflow_prompt_context:
                    raise ValueError("工作選擇已變更，請重新產生提示。")
            except ValueError as exc:
                self._workflow_prompt = ""
                self._render_workflow_prompt()
                messagebox.showinfo("請重新確認工作", str(exc), parent=self)
                return
            self.clipboard_clear()
            self.clipboard_append(self._workflow_prompt)
            self._status_text.set("已複製提示；請貼到開啟本專案的 Codex 聊天。")
