"""GitHub board behavior against a deterministic, local fake API."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlparse

from devworkbench.github_service import API, GitHubError, GitHubService, STATUS_LABELS


REPOSITORY = "example/rehab"
PREFIX = "/repos/" + REPOSITORY


class FakeService(GitHubService):
    def __init__(self, root):
        super().__init__(root, REPOSITORY)
        self.calls = []
        self.failure = None
        self.counter = 1
        self.remote_repo = {"default_branch": "master", "permissions": {"push": True}}
        self.remote_people = [{"login": "Alice", "avatar_url": "https://github.com/alice.png"}, {"login": "Bob"}]
        self.remote_login = "Alice"
        self.remote_branches = [{"name": "master", "commit": {"sha": "a" * 40}}]
        self.remote_pulls = []
        self.remote_labels = {"bug", "keep-me"}
        self.remote_issues = [{"number": 8, "title": "開發工作台", "body": "內容", "state": "open",
                               "html_url": "https://github.com/example/rehab/issues/8",
                               "labels": [{"name": "keep-me"}], "assignees": [], "updated_at": "v1"}]

    def _request(self, method, path, data=None):
        if self.failure:
            raise self.failure
        parsed = urlparse(path)
        path = unquote(parsed.path)
        self.calls.append((method, path, deepcopy(data)))
        if path == "/user":
            if self._token == "invalid":
                raise GitHubError("認證失敗", 401)
            return {"login": self.remote_login}, {}
        if path == PREFIX:
            return deepcopy(self.remote_repo), {}
        if method == "GET" and path.endswith("/assignees"):
            return deepcopy(self.remote_people), {}
        if method == "GET" and path == PREFIX + "/branches":
            return deepcopy(self.remote_branches), {}
        if method == "GET" and path == PREFIX + "/pulls":
            return deepcopy(self.remote_pulls), {}
        if method == "GET" and path == PREFIX + "/issues":
            return deepcopy(self.remote_issues), {}
        if path.startswith(PREFIX + "/git/ref/heads/"):
            name = path.split("/git/ref/heads/", 1)[1]
            for branch in self.remote_branches:
                if branch["name"] == name:
                    return {"object": {"sha": branch["commit"]["sha"]}}, {}
            raise GitHubError("不存在", 404)
        if method == "POST" and path == PREFIX + "/git/refs":
            name = data["ref"].removeprefix("refs/heads/")
            self.remote_branches.append({"name": name, "commit": {"sha": data["sha"]}})
            return {"object": {"sha": data["sha"]}}, {}
        if method == "POST" and path == PREFIX + "/labels":
            self.remote_labels.add(data["name"])
            return deepcopy(data), {}
        if path.startswith(PREFIX + "/labels/"):
            name = path.split("/labels/", 1)[1]
            if name not in self.remote_labels:
                raise GitHubError("不存在", 404)
            return {"name": name}, {}
        if path.startswith(PREFIX + "/issues/"):
            tail = path.split("/issues/", 1)[1].split("/")
            issue = next((i for i in self.remote_issues if i["number"] == int(tail[0])), None)
            if issue is None:
                raise GitHubError("不存在", 404)
            if len(tail) == 1:
                if method == "PATCH":
                    if "state" in data:
                        issue["state"] = data["state"]
                    if "assignees" in data:
                        issue["assignees"] = [{"login": login} for login in data["assignees"]]
                    self.counter += 1
                    issue["updated_at"] = f"v{self.counter}"
                return deepcopy(issue), {}
            if tail[1] == "labels":
                if method == "POST":
                    for name in data["labels"]:
                        if not any(label["name"] == name for label in issue["labels"]):
                            issue["labels"].append({"name": name})
                elif method == "DELETE":
                    issue["labels"] = [label for label in issue["labels"] if label["name"] != tail[2]]
                return deepcopy(issue["labels"]), {}
        raise AssertionError(f"Unexpected fake API call: {method} {path}")


class GitHubBoardTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        environment = patch.dict(os.environ, {"GITHUB_TOKEN": "", "GH_TOKEN": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.service = FakeService(self.root)

    def authenticated(self):
        self.service.connect("unit-test-secret")
        self.service.sync()

    def test_public_sync_normalizes_actual_issues_branches_pulls_and_people(self):
        self.service.remote_branches.append({"name": "feature/8-implementation", "commit": {"sha": "b" * 40}})
        self.service.remote_pulls = [{"number": 9, "title": "工作台", "state": "open", "head": {"ref": "feature/8-implementation"}}]
        self.service.remote_issues.append({"number": 9, "pull_request": {}, "title": "PR should not be an issue"})
        state = self.service.sync()
        self.assertFalse(state["stale"])
        self.assertEqual(len(state["issues"]), 1)
        issue = state["issues"][0]
        self.assertEqual(issue["status"], "review")
        self.assertEqual(issue["branches"][0]["name"], "feature/8-implementation")
        self.assertEqual(issue["pull_requests"][0]["number"], 9)
        self.assertEqual([m["login"] for m in state["members"]], ["Alice", "Bob"])
        self.assertFalse(state["auth"]["authenticated"])
        self.assertTrue(state["synced_at"].endswith("+08:00"))

    def test_cached_data_is_stale_after_restart_and_does_not_restore_auth(self):
        self.authenticated()
        saved = (self.root / ".workbench/github-cache.json").read_text(encoding="utf-8")
        self.assertNotIn("unit-test-secret", saved)
        self.assertNotIn('"auth"', saved)
        restarted = FakeService(self.root).snapshot()
        self.assertTrue(restarted["stale"])
        self.assertIn("快取", restarted["sync_error"])
        self.assertEqual(len(restarted["issues"]), 1)
        self.assertFalse(restarted["auth"]["authenticated"])

    def test_failed_sync_preserves_previous_snapshot_and_timestamp(self):
        original = self.service.sync()
        self.service.failure = GitHubError("網路未連線")
        state = self.service.sync()
        self.assertTrue(state["stale"])
        self.assertEqual(state["sync_error"], "網路未連線")
        self.assertEqual(state["synced_at"], original["synced_at"])
        self.assertEqual(state["issues"], original["issues"])

    def test_recent_created_probe_recovers_issue_missing_from_updated_collection(self):
        original_request = self.service._request
        extra = {**deepcopy(self.service.remote_issues[0]), "number": 10, "title": "剛建立的工作"}
        self.service.remote_repo["open_issues_count"] = 2
        def request(method, path, data=None):
            if parse_qs(urlparse(path).query).get("sort") == ["created"]:
                return [extra], {}
            return original_request(method, path, data)
        with patch.object(self.service, "_request", side_effect=request):
            state = self.service.sync()
        self.assertFalse(state["stale"])
        self.assertEqual({i["number"] for i in state["issues"]}, {8, 10})

    def test_inconsistent_repository_issue_count_does_not_claim_fresh_data(self):
        original = self.service.sync()
        self.service.remote_repo["open_issues_count"] = 20
        self.service.remote_issues[0]["title"] = "已實際取得的新標題"
        state = self.service.sync()
        self.assertTrue(state["stale"])
        self.assertTrue(state["partial"])
        self.assertIn("尚未一致", state["sync_error"])
        self.assertEqual(state["issues"][0]["title"], "已實際取得的新標題")
        self.assertEqual(state["synced_at"], original["synced_at"])
        self.assertIsNotNone(state["fetched_at"])

    def test_first_partial_sync_displays_real_data_without_claiming_complete_sync(self):
        self.service.remote_repo["open_issues_count"] = 9
        state = self.service.sync()
        self.assertTrue(state["stale"])
        self.assertTrue(state["partial"])
        self.assertIn("部分資料", state["sync_error"])
        self.assertIsNone(state["synced_at"])
        self.assertIsNotNone(state["fetched_at"])
        self.assertEqual([i["number"] for i in state["issues"]], [8])
        self.assertEqual([b["name"] for b in state["branches"]], ["master"])
        self.assertEqual([m["login"] for m in state["members"]], ["Alice", "Bob"])
        restarted = FakeService(self.root).snapshot()
        self.assertTrue(restarted["stale"])
        self.assertIn("部分資料快取", restarted["sync_error"])
        self.assertEqual(len(restarted["issues"]), 1)

    def test_known_issue_and_created_branch_survive_lagging_collection_indexes(self):
        self.authenticated()
        self.service.create_branch(8, "confirmed-work")
        original_request = self.service._request
        def request(method, path, data=None):
            parsed = urlparse(path)
            if method == "GET" and parsed.path == PREFIX + "/issues":
                return [], {}
            if method == "GET" and parsed.path == PREFIX + "/branches":
                return [deepcopy(self.service.remote_branches[0])], {}
            return original_request(method, path, data)
        with patch.object(self.service, "_request", side_effect=request):
            state = self.service.sync()
        self.assertFalse(state["stale"])
        self.assertEqual(state["issues"][0]["number"], 8)
        self.assertEqual(state["issues"][0]["branches"][0]["name"], "feature/8-confirmed-work")

    def test_known_issue_is_rechecked_when_collection_updated_at_is_older(self):
        self.authenticated()
        self.service.update_issue(8, assignee="Bob")
        stale_issue = {**deepcopy(self.service.remote_issues[0]), "updated_at": "v1", "assignees": []}
        original_request = self.service._request
        def request(method, path, data=None):
            if method == "GET" and urlparse(path).path == PREFIX + "/issues":
                return [deepcopy(stale_issue)], {}
            return original_request(method, path, data)
        with patch.object(self.service, "_request", side_effect=request):
            state = self.service.sync()
        self.assertFalse(state["stale"])
        self.assertEqual(state["issues"][0]["assignees"], ["Bob"])

    def test_authentication_is_explicit_and_failed_connect_preserves_previous_login(self):
        with self.assertRaisesRegex(GitHubError, "認證"):
            self.service.create_branch(8)
        self.authenticated()
        with self.assertRaises(GitHubError):
            self.service.connect("invalid")
        self.assertEqual(self.service.snapshot()["auth"]["login"], "Alice")
        self.assertEqual(self.service._token, "unit-test-secret")
        self.service.connect("")
        self.assertFalse(self.service.snapshot()["auth"]["authenticated"])
        self.assertEqual(self.service._token, "")

    def test_in_progress_creates_remote_branch_from_latest_default_before_mutation(self):
        self.authenticated()
        self.service.remote_branches[0]["commit"]["sha"] = "c" * 40
        self.service.calls.clear()
        state = self.service.update_issue(8, status="in_progress", expected_updated_at="v1")
        branch = state["issues"][0]["branches"][0]
        self.assertEqual(branch["name"], "feature/8-alice")
        self.assertEqual(branch["sha"], "c" * 40)
        calls = self.service.calls
        created_at = next(i for i, call in enumerate(calls) if call[0] == "POST" and call[1].endswith("/git/refs"))
        updated_at = next(i for i, call in enumerate(calls) if call[0] == "PATCH")
        self.assertLess(created_at, updated_at)
        self.assertEqual(state["issues"][0]["status"], "in_progress")

    def test_other_collaborator_branch_does_not_replace_current_users_branch(self):
        self.service.remote_branches.append({"name": "feature/8-bob", "commit": {"sha": "b" * 40}})
        self.service.remote_issues[0]["assignees"] = [{"login": "Bob"}]
        self.authenticated()
        self.service.update_issue(8, status="in_progress")
        state = self.service.update_issue(8, status="review")
        branches = {b["name"]: b["sha"] for b in state["issues"][0]["branches"]}
        self.assertEqual(branches, {"feature/8-bob": "b" * 40, "feature/8-alice": "a" * 40})
        self.assertEqual(state["issues"][0]["assignees"], ["Bob"])
        self.assertEqual(state["issues"][0]["state"], "open")
        self.assertEqual(sum(call[0] == "POST" and call[1].endswith("/git/refs") for call in self.service.calls), 1)

    def test_two_authenticated_collaborators_create_separate_idempotent_branches(self):
        self.service.remote_issues[0]["assignees"] = [{"login": "Alice"}]
        self.authenticated()
        alice = self.service.create_branch(8)
        self.service.remote_login = "Bob"
        self.service.connect("bobs-unit-test-secret")
        bob = self.service.create_branch(8)
        self.assertEqual(alice["name"], "feature/8-alice")
        self.assertEqual(bob["name"], "feature/8-bob")
        self.assertEqual(self.service.create_branch(8), bob)
        self.assertEqual(self.service.remote_issues[0]["assignees"], [{"login": "Alice"}])
        self.assertEqual(sum(call[0] == "POST" and call[1].endswith("/git/refs") for call in self.service.calls), 2)

    def test_default_branch_rejects_unconfirmed_login_without_guessing_from_assignee(self):
        self.service.remote_issues[0]["assignees"] = [{"login": "Bob"}]
        self.authenticated()
        self.service._auth["login"] = None
        original = self.service.snapshot()
        self.service.calls.clear()
        with self.assertRaisesRegex(GitHubError, "尚未確認.*GitHub 帳號"):
            self.service.create_branch(8)
        self.assertEqual(self.service.calls, [])
        self.assertEqual(self.service.snapshot(), original)

    def test_done_refuses_status_and_assignment_before_any_request(self):
        self.authenticated()
        original = self.service.snapshot()
        self.service.calls.clear()
        with self.assertRaisesRegex(GitHubError, "驗收.*PR 合併") as rejected:
            self.service.update_issue(8, status="done", assignee="Bob", expected_updated_at="v1")
        self.assertNotIn("部分操作可能已送出", str(rejected.exception))
        self.assertEqual(self.service.calls, [])
        self.assertEqual(self.service.snapshot(), original)
        self.assertEqual(self.service.remote_issues[0]["state"], "open")
        self.assertEqual(self.service.remote_issues[0]["assignees"], [])

    def test_closed_issue_from_github_remains_displayed_as_done(self):
        self.service.remote_issues[0]["state"] = "closed"
        state = self.service.sync()
        self.assertEqual(state["issues"][0]["status"], "done")
        self.assertTrue(all(call[0] == "GET" for call in self.service.calls))

    def test_create_branch_is_idempotent_and_never_checks_out_local_files(self):
        self.authenticated()
        first = self.service.create_branch(8, "developer-work")
        second = self.service.create_branch(8, "developer-work")
        self.assertEqual(first, second)
        self.assertEqual(first["name"], "feature/8-developer-work")
        self.assertEqual(sum(call[0] == "POST" and call[1].endswith("/git/refs") for call in self.service.calls), 1)
        with self.assertRaises(GitHubError):
            self.service.create_branch(8, "../master")

    def test_moving_status_only_adds_and_removes_managed_labels(self):
        self.authenticated()
        self.service.update_issue(8, status="in_progress")
        state = self.service.update_issue(8, status="review")
        labels = state["issues"][0]["labels"]
        self.assertIn("keep-me", labels)
        self.assertIn(STATUS_LABELS["review"], labels)
        self.assertNotIn(STATUS_LABELS["in_progress"], labels)
        patches = [call[2] for call in self.service.calls if call[0] == "PATCH"]
        self.assertTrue(all("labels" not in payload for payload in patches))
        deleted = [call[1] for call in self.service.calls if call[0] == "DELETE"]
        self.assertTrue(all("workbench:" in path for path in deleted))

    def test_explicit_managed_status_has_priority_over_inferred_open_pr_review(self):
        self.service.remote_pulls = [{"number": 9, "state": "open", "head": {"ref": "feature/8-task"}}]
        self.service.remote_issues[0]["labels"].append({"name": STATUS_LABELS["in_progress"]})
        self.assertEqual(self.service.sync()["issues"][0]["status"], "in_progress")

    def test_only_current_assignable_members_can_be_assigned_and_unassign_is_explicit(self):
        self.authenticated()
        with self.assertRaisesRegex(GitHubError, "可指派"):
            self.service.update_issue(8, assignee="Unknown")
        self.assertFalse(any(call[0] == "PATCH" for call in self.service.calls))
        state = self.service.update_issue(8, assignee="bob")
        self.assertEqual(state["issues"][0]["assignees"], ["Bob"])
        state = self.service.update_issue(8, assignee="")
        self.assertEqual(state["issues"][0]["assignees"], [])

    def test_remote_updated_at_conflict_rejects_write_before_branch_or_labels(self):
        self.authenticated()
        self.service.remote_issues[0]["updated_at"] = "someone-else-updated"
        self.service.calls.clear()
        with self.assertRaisesRegex(GitHubError, "其他人更新"):
            self.service.update_issue(8, status="in_progress", expected_updated_at="v1")
        self.assertTrue(all(call[0] == "GET" for call in self.service.calls))

    def test_partial_mutation_failure_marks_snapshot_stale_and_next_sync_recovers(self):
        self.authenticated()
        original_request = self.service._request
        def request(method, path, data=None):
            if method == "PATCH":
                raise GitHubError("模擬最後一步失敗", 403)
            return original_request(method, path, data)
        with patch.object(self.service, "_request", side_effect=request):
            with self.assertRaisesRegex(GitHubError, "部分操作可能已送出"):
                self.service.update_issue(8, status="in_progress")
        state = self.service.snapshot()
        self.assertTrue(state["stale"])
        self.assertIn("尚未全部確認", state["sync_error"])
        refreshed = self.service.sync()
        self.assertFalse(refreshed["stale"])
        self.assertEqual(refreshed["issues"][0]["status"], "in_progress")
        self.assertEqual(len(refreshed["issues"][0]["branches"]), 1)

    def test_registered_non_assignable_members_are_visible_but_unknown_identity_is_omitted(self):
        target = self.root / "docs/collaboration/team.json"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps({"members": [
            {"id": "alice-stable", "github": "Alice", "display_name": "組員甲"},
            {"id": "future", "github": "FutureMember", "display_name": "尚未加入"},
            {"id": "unidentified", "github": None, "display_name": "未知"},
        ]}), encoding="utf-8")
        state = self.service.sync()
        self.assertEqual(state["members"][0]["id"], "alice-stable")
        self.assertEqual(state["members"][0]["display_name"], "組員甲")
        future = next(m for m in state["members"] if m["login"] == "FutureMember")
        self.assertFalse(future["assignable"])
        self.assertFalse(any(m["id"] == "unidentified" for m in state["members"]))

    def test_git_credentials_do_not_prompt_print_or_persist_the_secret(self):
        self.service.sync()
        completed = subprocess.CompletedProcess([], 0, "protocol=https\nusername=Alice\npassword=test-gcm-secret\n", "")
        with patch("devworkbench.github_service.subprocess.run", return_value=completed) as runner:
            state = self.service.use_git_credentials()
        self.assertEqual(state["auth"]["source"], "git-credential-manager")
        self.assertEqual(runner.call_args.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(runner.call_args.kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertNotIn("test-gcm-secret", repr(runner.call_args.args))
        saved = (self.root / ".workbench/github-cache.json").read_text(encoding="utf-8")
        self.assertNotIn("test-gcm-secret", saved)


class GitHubTransportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        with patch.dict(os.environ, {"GITHUB_TOKEN": "", "GH_TOKEN": ""}):
            self.service = GitHubService(Path(temporary.name), REPOSITORY)

    def test_pagination_follows_link_header_instead_of_truncating_first_page(self):
        replies = [([{"number": 1}], {"Link": f'<{API}{PREFIX}/issues?per_page=100&page=2>; rel="next"'}),
                   ([{"number": 2}], {})]
        with patch.object(self.service, "_request", side_effect=replies) as request:
            result = self.service._paginate(PREFIX + "/issues", state="all")
        self.assertEqual(result, [{"number": 1}, {"number": 2}])
        self.assertIn("state=all", request.call_args_list[0].args[1])
        self.assertTrue(request.call_args_list[1].args[1].endswith("page=2"))

    def test_untrusted_pagination_urls_are_rejected_before_credentials_are_sent(self):
        self.service._token = "secret-not-for-output"
        with patch("devworkbench.github_service.urlopen") as opener:
            with self.assertRaises(GitHubError):
                self.service._request("GET", "https://untrusted.example/api")
        opener.assert_not_called()

    def test_http_and_connection_errors_do_not_echo_credentials_or_payload(self):
        self.service._token = "secret-not-for-output"
        error = HTTPError(API + PREFIX, 403, "secret-not-for-output", {}, BytesIO(b"secret-not-for-output"))
        for failure in (error, URLError("secret-not-for-output")):
            with self.subTest(failure=type(failure).__name__):
                with patch("devworkbench.github_service.urlopen", side_effect=failure):
                    with self.assertRaises(GitHubError) as context:
                        self.service._request("GET", PREFIX)
                self.assertNotIn("secret-not-for-output", str(context.exception))

    def test_page_limit_reports_incomplete_fetch_instead_of_claiming_success(self):
        data = ([{"number": 1}], {"link": f'<{API}{PREFIX}/issues?page=2>; rel="next"'})
        with patch.object(self.service, "_request", return_value=data):
            with self.assertRaisesRegex(GitHubError, "完整資料"):
                self.service._paginate(PREFIX + "/issues")


if __name__ == "__main__":
    unittest.main()
