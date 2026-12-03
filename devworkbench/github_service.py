"""GitHub-backed work board using the standard library only.

Credentials stay in process memory. Local cache is a dated snapshot, not a
second task database. Work branches are created remotely; this module never
changes the caller's working tree.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import wraps
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen


API = "https://api.github.com"
API_VERSION = "2026-03-10"
STATUS_LABELS = {
    "todo": "workbench:todo",
    "in_progress": "workbench:in-progress",
    "review": "workbench:review",
}
LABEL_COLORS = {"todo": "64748b", "in_progress": "2563eb", "review": "a855f7"}
BRANCH_PATTERN = re.compile(r"^feature/(\d+)-[a-z0-9][a-z0-9-]*$")


class GitHubError(ValueError):
    """A safe, user-facing error without credentials or response payloads."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class _RejectedMutation(GitHubError):
    """A local preflight refusal; no remote mutation has been attempted."""


def _stamp():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _issue_number(value):
    if type(value) is not int or value < 1:
        raise GitHubError("Issue 編號必須是正整數。")
    return value


def _branch_issue(name):
    match = BRANCH_PATTERN.fullmatch(name)
    return int(match.group(1)) if match else None


def _guard_mutation(function):
    @wraps(function)
    def guarded(self, *args, **kwargs):
        with self._lock:
            try:
                return function(self, *args, **kwargs)
            except _RejectedMutation:
                raise
            except (GitHubError, KeyError, TypeError, AttributeError) as error:
                message = str(error) if isinstance(error, GitHubError) else "GitHub 回傳的變更資料格式不正確。"
                message += " 變更尚未全部確認；部分操作可能已送出，請重新同步 GitHub 確認。"
                self._state["stale"] = True
                self._state["sync_error"] = message
                self._save_cache()
                raise GitHubError(message, getattr(error, "status", None)) from None
    return guarded


class GitHubService:
    def __init__(self, root: Path, repository="Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker"):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise GitHubError("儲存庫格式必須為 owner/repository。")
        self.root = Path(root).resolve()
        self.repository = repository
        self._prefix = f"/repos/{repository}"
        self._lock = threading.RLock()
        self._token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
        self._source = "environment" if self._token else "none"
        self._auth = {"authenticated": False, "source": self._source, "login": None,
                      "can_write": False, "can_create_branch": False}
        self._cache_path = self.root / ".workbench" / "github-cache.json"
        self._state = self._empty()
        self._load_cache()

    def _empty(self):
        return {"repository": self.repository, "default_branch": "master", "synced_at": None,
                "fetched_at": None, "partial": False, "stale": True, "sync_error": None, "members": [], "issues": [], "branches": [],
                "pull_requests": []}

    def _load_cache(self):
        if not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            required = {"repository", "default_branch", "synced_at", "members", "issues", "branches", "pull_requests"}
            if not isinstance(data, dict) or not required.issubset(data) or data["repository"] != self.repository:
                raise ValueError("invalid cache")
            if any(not isinstance(data[key], list) for key in ("members", "issues", "branches", "pull_requests")):
                raise ValueError("invalid cache")
            data.pop("auth", None)
            data["stale"] = True
            data["sync_error"] = ("目前顯示上次儲存的部分資料快取，請按「同步 GitHub」再試。" if data.get("partial") else
                                  "目前顯示上次儲存的快取，請按「同步 GitHub」取得最新資料。")
            self._state = data
        except (OSError, ValueError, TypeError):
            self._state["sync_error"] = "無法讀取本機快取，請重新同步 GitHub。"

    def _save_cache(self):
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._cache_path.with_suffix(".tmp")
            # Only normalized public work data is stored, never authentication.
            data = {key: value for key, value in self._state.items() if key != "auth"}
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(self._cache_path)
        except OSError:
            # A successful remote synchronization is still usable in memory.
            self._state["cache_error"] = "GitHub 資料已取得，但無法儲存本機快取。"

    def snapshot(self):
        with self._lock:
            result = deepcopy(self._state)
            result["auth"] = deepcopy(self._auth)
            return result

    def _request(self, method, path, data=None):
        url = path if path.startswith("https://") else API + path
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "api.github.com" or parsed.username or parsed.password:
            raise GitHubError("拒絕非 GitHub API 的請求網址。")
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION,
                   "User-Agent": "SeniorRehab-DevelopmentWorkbench/1.0"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        payload = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            request = Request(url, data=payload, headers=headers, method=method)
            with urlopen(request, timeout=25) as response:
                if urlparse(response.geturl()).netloc != "api.github.com":
                    raise GitHubError("GitHub API 轉址到不允許的主機。")
                body = response.read()
                decoded = json.loads(body.decode("utf-8")) if body else None
                return decoded, dict(response.headers.items())
        except HTTPError as error:
            messages = {
                401: "GitHub 認證失敗，請重新連線或更新 token。",
                403: "GitHub 拒絕操作，請檢查帳號權限、token 範圍或 API 速率限制。",
                404: "找不到 GitHub 資源，或目前帳號沒有讀取權限。",
                409: "GitHub 資源發生衝突，請重新同步後再試。",
                422: "GitHub 無法接受這次變更，請檢查分支、標籤及指派權限。",
                429: "GitHub API 已達速率限制，請稍後再同步。",
            }
            raise GitHubError(messages.get(error.code, f"GitHub 請求失敗（HTTP {error.code}），請稍後重試。"), error.code) from None
        except (URLError, TimeoutError, OSError):
            raise GitHubError("無法連線 GitHub，請檢查網路後重試；畫面會保留上次快取。") from None
        except (UnicodeError, json.JSONDecodeError):
            raise GitHubError("GitHub 回傳無法解析的資料，請稍後重試。") from None

    def _get(self, path):
        return self._request("GET", path)[0]

    def _paginate(self, endpoint, **parameters):
        params = {**parameters, "per_page": 100, "page": 1}
        path = endpoint + "?" + urlencode(params)
        rows = []
        for _ in range(100):
            data, headers = self._request("GET", path)
            if not isinstance(data, list):
                raise GitHubError("GitHub 分頁資料格式不正確，尚未更新快取。")
            rows.extend(data)
            link = next((v for k, v in headers.items() if k.lower() == "link"), "")
            following = re.search(r'<([^>]+)>;\s*rel="next"', link)
            if not following:
                return rows
            path = following.group(1)
        raise GitHubError("GitHub 資料超過 100 頁，尚未取得完整資料，已保留舊快取。")

    def _set_auth(self, user, repository):
        permissions = repository.get("permissions") or {}
        write = any(permissions.get(key) for key in ("push", "maintain", "admin", "triage"))
        self._auth = {"authenticated": True, "source": self._source, "login": user["login"],
                      "can_write": write, "can_create_branch": any(permissions.get(key) for key in ("push", "maintain", "admin"))}

    def connect(self, token: str):
        with self._lock:
            if not isinstance(token, str) or any(c in token for c in "\r\n"):
                raise GitHubError("認證內容格式不正確。")
            if not token.strip():
                self._token = ""
                self._source = "none"
                self._auth = {"authenticated": False, "source": "none", "login": None,
                              "can_write": False, "can_create_branch": False}
                return self.snapshot()
            old = (self._token, self._source, deepcopy(self._auth))
            self._token, self._source = token.strip(), "session-token"
            try:
                user = self._get("/user")
                repo = self._get(self._prefix)
                if not isinstance(user, dict) or not user.get("login"):
                    raise GitHubError("無法確認 GitHub 登入帳號。")
                self._set_auth(user, repo)
            except (GitHubError, KeyError, TypeError):
                self._token, self._source, self._auth = old
                raise GitHubError("無法驗證 GitHub 認證，請檢查 token 與儲存庫權限。") from None
            return self.snapshot()

    def use_git_credentials(self):
        with self._lock:
            request = f"protocol=https\nhost=github.com\npath={self.repository}.git\n\n"
            env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "Never"}
            try:
                result = subprocess.run(["git", "credential", "fill"], input=request, text=True,
                                        capture_output=True, timeout=20, cwd=self.root, env=env,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                raise GitHubError("無法讀取本機 Git 認證；可改用僅限本次工作階段的 token。") from None
            if result.returncode:
                raise GitHubError("本機沒有可用的 GitHub Git 認證，請先登入 Git 或使用 token。")
            values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
            secret = values.get("password")
            if not secret:
                raise GitHubError("本機 Git 認證未包含可用的 GitHub token。")
            self.connect(secret)
            self._source = "git-credential-manager"
            self._auth["source"] = self._source
            return self.snapshot()

    def _normalize_branch(self, raw):
        name = raw["name"]
        return {"name": name, "sha": raw.get("commit", {}).get("sha") or raw.get("sha"),
                "url": f"https://github.com/{self.repository}/tree/{quote(name, safe='/')}",
                "issue_number": _branch_issue(name), "protected": bool(raw.get("protected"))}

    def _normalize_pull(self, raw):
        head = (raw.get("head") or {}).get("ref", "")
        return {"number": raw["number"], "title": raw.get("title", ""), "url": raw.get("html_url", ""),
                "state": raw.get("state", "open"), "head": head,
                "merged": bool(raw.get("merged_at")), "draft": bool(raw.get("draft")),
                "issue_number": _branch_issue(head)}

    def _normalize_issue(self, raw, branches, pulls):
        labels = [x["name"] if isinstance(x, dict) else x for x in raw.get("labels", [])]
        status = "todo"
        if STATUS_LABELS["review"] in labels:
            status = "review"
        elif STATUS_LABELS["in_progress"] in labels:
            status = "in_progress"
        number = raw["number"]
        related_pulls = [p for p in pulls if p.get("issue_number") == number]
        if raw.get("state") == "closed":
            status = "done"
        elif not any(label in STATUS_LABELS.values() for label in labels) and any(p["state"] == "open" and not p.get("draft") for p in related_pulls):
            status = "review"
        return {"number": number, "title": raw.get("title", ""), "body": raw.get("body") or "",
                "url": raw.get("html_url", ""), "state": raw.get("state", "open"), "status": status,
                "assignees": [person["login"] for person in raw.get("assignees", [])], "labels": labels,
                "updated_at": raw.get("updated_at"),
                "branches": [b for b in branches if b.get("issue_number") == number], "pull_requests": related_pulls}

    def _members(self, raw):
        registered = {}
        try:
            data = json.loads((self.root / "docs/collaboration/team.json").read_text(encoding="utf-8-sig"))
            registered = {row["github"].lower(): row for row in data["members"] if row.get("github")}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        members = []
        for person in raw:
            profile = registered.pop(person["login"].lower(), {})
            members.append({"id": profile.get("id", person["login"].lower()), "login": person["login"],
                            "display_name": profile.get("display_name", person["login"]),
                            "avatar_url": person.get("avatar_url", ""), "assignable": True})
        for profile in registered.values():
            members.append({"id": profile["id"], "login": profile["github"],
                            "display_name": profile.get("display_name", profile["github"]),
                            "avatar_url": "", "assignable": False})
        return members

    def sync(self):
        with self._lock:
            try:
                repo = self._get(self._prefix)
                if self._token:
                    user = self._get("/user")
                    self._set_auth(user, repo)
                branches = [self._normalize_branch(b) for b in self._paginate(self._prefix + "/branches")]
                names = {b["name"] for b in branches}
                missing_branches = [b for b in self._state["branches"] if b["name"] not in names]
                if len(missing_branches) > 100:
                    raise GitHubError("GitHub 分支清單差異過大，尚未取得完整資料，請稍後重試。")
                for known in missing_branches:
                    try:
                        reference = self._get(self._prefix + "/git/ref/" + quote("heads/" + known["name"], safe="/"))
                        branches.append(self._normalize_branch({"name": known["name"], "sha": reference["object"]["sha"]}))
                    except GitHubError as error:
                        if error.status not in (404, 410):
                            raise
                pulls = [self._normalize_pull(p) for p in self._paginate(self._prefix + "/pulls", state="all")]
                raw_issues = self._paginate(self._prefix + "/issues", state="all", sort="updated")
                # GitHub's differently sorted collection responses can briefly
                # disagree after issue creation. Probe the newest created page
                # and preserve the newest copy of each issue before counting.
                newest, _ = self._request("GET", self._prefix + "/issues?" + urlencode(
                    {"state": "all", "sort": "created", "direction": "desc", "per_page": 100}))
                if not isinstance(newest, list):
                    raise GitHubError("GitHub 最新工作清單格式不正確，尚未更新快取。")
                unique = {}
                for issue in raw_issues + newest:
                    previous = unique.get(issue["number"])
                    if previous is None or (issue.get("updated_at") or "") >= (previous.get("updated_at") or ""):
                        unique[issue["number"]] = issue
                # Preserve confirmed mutations while collection indexes catch up.
                known_issues = {issue["number"]: issue for issue in self._state["issues"]}
                probe = {number for number, known in known_issues.items() if number not in unique or
                         (known.get("updated_at") or "") > (unique[number].get("updated_at") or "")}
                probe.update(b["issue_number"] for b in branches if b["issue_number"] is not None and b["issue_number"] not in unique)
                if len(probe) > 100:
                    raise GitHubError("GitHub 工作清單差異過大，尚未取得完整資料，請稍後重試。")
                for number in sorted(probe):
                    try:
                        unique[number] = self._issue(number)
                    except GitHubError as error:
                        if error.status not in (404, 410):
                            raise
                raw_issues = list(unique.values())
                expected_open = repo.get("open_issues_count")
                actual_open = sum(issue.get("state") == "open" for issue in raw_issues)
                partial = type(expected_open) is int and expected_open != actual_open
                warning = "GitHub 工作清單尚未一致，目前是部分資料；請稍後重新同步。" if partial else None
                people = self._paginate(self._prefix + "/assignees")
                issues = [self._normalize_issue(i, branches, pulls) for i in raw_issues if "pull_request" not in i]
                fetched_at = _stamp()
                last_complete = self._state["synced_at"] if partial else fetched_at
                self._state = {"repository": self.repository, "default_branch": repo["default_branch"],
                               "synced_at": last_complete, "fetched_at": fetched_at, "partial": partial,
                               "stale": partial, "sync_error": warning,
                               "members": self._members(people), "issues": issues,
                               "branches": branches, "pull_requests": pulls}
                self._save_cache()
            except (GitHubError, KeyError, TypeError, AttributeError) as error:
                self._state["stale"] = True
                self._state["sync_error"] = str(error) if isinstance(error, GitHubError) else "GitHub 資料格式不正確，已保留上次快取。"
            return self.snapshot()

    def _require_auth(self):
        if not self._token or not self._auth["authenticated"]:
            raise GitHubError("請先連接 GitHub 認證，再分派工作、更新進度或建立分支。")

    def _issue(self, number):
        number = _issue_number(number)
        raw = self._get(f"{self._prefix}/issues/{number}")
        if not isinstance(raw, dict) or "pull_request" in raw or raw.get("number") != number:
            raise GitHubError("此工作編號不是一般 GitHub Issue。")
        return raw

    @_guard_mutation
    def create_branch(self, number: int, slug: str | None = None):
        with self._lock:
            self._require_auth()
            number = _issue_number(number)
            if slug is None:
                login = self._auth.get("login")
                if not isinstance(login, str) or not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", login):
                    raise _RejectedMutation("尚未確認本次登入的 GitHub 帳號，請重新連線後再建立自己的工作分支。")
                slug = login.lower()
            if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or len(slug) > 80:
                raise _RejectedMutation("分支簡稱只能使用小寫英數字與連字號，最長 80 字。")
            self._issue(number)
            name = f"feature/{number}-{slug}"
            ref_path = self._prefix + "/git/ref/" + quote("heads/" + name, safe="/")
            try:
                existing = self._get(ref_path)
                raw = {"name": name, "sha": existing["object"]["sha"]}
            except GitHubError as error:
                if error.status != 404:
                    raise
                repo = self._get(self._prefix)
                default = repo["default_branch"]
                base = self._get(self._prefix + "/git/ref/" + quote("heads/" + default, safe="/"))
                try:
                    created, _ = self._request("POST", self._prefix + "/git/refs",
                                               {"ref": "refs/heads/" + name, "sha": base["object"]["sha"]})
                    raw = {"name": name, "sha": created["object"]["sha"]}
                except GitHubError as create_error:
                    if create_error.status != 422:
                        raise
                    # Another developer may have just created the same branch.
                    existing = self._get(ref_path)
                    raw = {"name": name, "sha": existing["object"]["sha"]}
            branch = self._normalize_branch(raw)
            self._state["branches"] = [b for b in self._state["branches"] if b["name"] != name] + [branch]
            for issue in self._state["issues"]:
                if issue["number"] == number:
                    issue["branches"] = [b for b in self._state["branches"] if b["issue_number"] == number]
            self._save_cache()
            return deepcopy(branch)

    def _ensure_label(self, status):
        name = STATUS_LABELS[status]
        path = self._prefix + "/labels/" + quote(name, safe="")
        try:
            self._get(path)
        except GitHubError as error:
            if error.status != 404:
                raise
            try:
                self._request("POST", self._prefix + "/labels",
                              {"name": name, "color": LABEL_COLORS[status], "description": "Development Workbench 工作狀態"})
            except GitHubError as create_error:
                if create_error.status != 422:
                    raise
                self._get(path)

    @_guard_mutation
    def update_issue(self, number: int, status: str | None = None, assignee: str | None = None,
                     expected_updated_at: str | None = None):
        with self._lock:
            if status == "done":
                raise _RejectedMutation("工作台不能直接將任務標為已完成或關閉 Issue；請先提交審查，完成驗收後透過 PR 合併關閉。尚未送出變更。")
            self._require_auth()
            number = _issue_number(number)
            if status is not None and status not in STATUS_LABELS:
                raise GitHubError("未知的工作狀態。")
            if assignee is not None and not isinstance(assignee, str):
                raise GitHubError("負責人必須是 GitHub 帳號，取消指派請使用空字串。")
            current = self._issue(number)
            if expected_updated_at is not None and current.get("updated_at") != expected_updated_at:
                raise GitHubError("這項工作已被其他人更新，請先同步 GitHub 後再移動或分派。", 409)
            payload = {}
            if assignee is not None:
                if assignee:
                    available = self._paginate(self._prefix + "/assignees")
                    canonical = next((p["login"] for p in available if p["login"].lower() == assignee.lower()), None)
                    if canonical is None:
                        raise GitHubError("這個帳號目前不在 GitHub 可指派名單內，請先邀請組員並重新同步。")
                    payload["assignees"] = [canonical]
                else:
                    payload["assignees"] = []
            if status in ("in_progress", "review"):
                # Two collaborators on one Issue each need their own branch.
                # create_branch checks the exact authenticated user's ref and
                # reuses it without moving or replacing an existing branch.
                self.create_branch(number)
            if status is not None:
                payload["state"] = "open"
                # Add/delete only our own labels; never replace the full label set.
                labels = [x["name"] if isinstance(x, dict) else x for x in current.get("labels", [])]
                target = STATUS_LABELS.get(status)
                if target and target not in labels:
                    self._ensure_label(status)
                    self._request("POST", f"{self._prefix}/issues/{number}/labels", {"labels": [target]})
                for label in labels:
                    if label in STATUS_LABELS.values() and label != target:
                        try:
                            self._request("DELETE", f"{self._prefix}/issues/{number}/labels/{quote(label, safe='')}")
                        except GitHubError as error:
                            if error.status != 404:
                                raise
            if not payload:
                return self.snapshot()
            updated, _ = self._request("PATCH", f"{self._prefix}/issues/{number}", payload)
            normalized = self._normalize_issue(updated, self._state["branches"], self._state["pull_requests"])
            self._state["issues"] = [i for i in self._state["issues"] if i["number"] != number] + [normalized]
            self._save_cache()
            # If refreshing fails, preserve the confirmed mutation and flag it stale.
            return self.sync()
