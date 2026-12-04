"""Work preparation tests use isolated repositories and no GitHub writes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from devworkbench.workflow import WorkflowManager


class WorkflowSelectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="workflow 選擇 ")
        self.addCleanup(temporary.cleanup)
        # Windows CI may expose TEMP through an 8.3 alias (RUNNER~1).
        # The manager resolves its root; compare the same canonical directory.
        self.root = Path(temporary.name).resolve()
        (self.root / "docs/collaboration").mkdir(parents=True)
        (self.root / "docs/collaboration/team.json").write_text(json.dumps({"members": [
            {"id": "alice", "github": "Alice", "display_name": "Alice"},
            {"id": "bob", "github": "Bob", "display_name": "Bob"},
            {"id": "unidentified", "github": None}]}), encoding="utf-8")
        self.manager = WorkflowManager(self.root)

    def test_selection_round_trip_only_saves_explicit_work_fields(self):
        self.assertEqual(self.manager.load_selection(), {})
        saved = self.manager.save_selection("alice", "3", "rehab-dev")
        self.assertEqual(self.manager.load_selection(), saved)
        self.assertEqual(saved, {"member": "alice", "issue": 3, "environment": "rehab-dev"})
        self.assertEqual([person["id"] for person in self.manager.members()], ["alice", "bob"])
        self.assertEqual(self.manager.branch_name(3, "alice"), "feature/3-alice")
        self.assertEqual(self.manager.branch_name(3, "bob"), "feature/3-bob")

    def test_invalid_identity_issue_and_environment_do_not_write_settings(self):
        for member, issue, environment in [("unidentified", 3, None), ("other", 3, None),
                                           ("alice", True, None), ("alice", 0, None),
                                           ("alice", "3;echo secret", None), ("alice", 3, "../outside"),
                                           ("alice", 3, "con")]:
            with self.subTest(member=member, issue=issue, environment=environment), self.assertRaises(ValueError):
                self.manager.save_selection(member, issue, environment)
        self.assertFalse((self.root / ".workbench").exists())

    def test_invalid_saved_fields_are_rejected_without_returning_extra_data(self):
        folder = self.root / ".workbench"
        folder.mkdir()
        (folder / "workflow.json").write_text('{"member":"alice","issue":3,"environment":null,"token":"x"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重新選擇"):
            self.manager.load_selection()

    def test_symlinked_selection_is_not_followed_or_overwritten(self):
        folder = self.root / ".workbench"
        folder.mkdir()
        target = self.root / "outside.json"
        target.write_text("keep", encoding="utf-8")
        try:
            (folder / "workflow.json").symlink_to(target)
        except OSError as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "符號連結"):
            self.manager.save_selection("alice", 3)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_all_prompts_protect_work_identity_archive_and_issue_scope(self):
        for intent in ("start", "resume", "test", "review"):
            with self.subTest(intent=intent):
                text = self.manager.build_prompt(intent, "bob", 3)
                for expected in (str(self.root), "member ID：bob", "GitHub 帳號：Bob", "Issue #3",
                                 "feature/3-bob", "AGENTS.md", "messages.json", "未提交修改", "git log", "git show"):
                    self.assertIn(expected, text)
                self.assertIn("尚未選定可用環境", text)
                self.assertIn("不再要求建立對話 session", text)
                self.assertNotIn("--parent", text)
                self.assertNotIn("保存實際取得的全部", text)
        review = self.manager.build_prompt("review", "alice", 3)
        self.assertIn("預設使用 Refs #3", review)
        self.assertIn("不要自動關閉 Issue", review)
        with self.assertRaises(ValueError):
            self.manager.build_prompt("unknown", "alice", 3)

    def test_selected_environment_uses_verified_full_interpreter_path(self):
        python = self.root / ".venvs/rehab-dev/Scripts/python.exe"
        with mock.patch("devworkbench.workflow.EnvironmentManager.inspect", return_value={
            "status": "ready", "python_path": str(python), "error": None,
        }) as inspect:
            text = self.manager.build_prompt("test", "alice", 3, "rehab-dev")
        inspect.assert_called_once_with("rehab-dev")
        self.assertIn(str(python.resolve()), text)
        self.assertIn("sys.executable", text)
        self.assertIn("-m pip", text)

    def test_failed_or_external_environment_never_generates_execution_prompt(self):
        for env in ({"status": "failed", "python_path": str(self.root / ".venvs/dev/python"), "error": "failed"},
                    {"status": "ready", "python_path": str(self.root / "global-python"), "error": None}):
            with self.subTest(env=env), mock.patch("devworkbench.workflow.EnvironmentManager.inspect", return_value=env), self.assertRaisesRegex(ValueError, "尚未就緒"):
                self.manager.build_prompt("test", "alice", 3, "dev")


@unittest.skipUnless(shutil.which("git"), "Git is required")
class WorkflowGitTests(unittest.TestCase):
    def setUp(self):
        WorkflowSelectionTests.setUp(self)
        self.env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
                    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_COUNT": "0"}
        self.git("init", "-b", "master")
        (self.root / ".gitignore").write_text(".workbench/\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-m", "初始測試")
        remote_temp = tempfile.TemporaryDirectory(prefix="workflow remote ")
        self.addCleanup(remote_temp.cleanup)
        self.remote = Path(remote_temp.name) / "remote.git"
        self.git("init", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-u", "origin", "master")

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            self.fail(f"Test Git command failed: {args}: {result.stderr}")
        return result.stdout.strip()

    def test_new_branch_starts_at_remote_master_without_tracking_master(self):
        state = self.manager.prepare_local_branch(3, "alice")
        self.assertEqual(state["branch"], "feature/3-alice")
        self.assertFalse(state["dirty"])
        self.assertIsNone(state["tracking"])
        self.assertEqual(state["upload_status"], "not_pushed")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/master"))
        self.assertFalse(state["remote_checked"])

    def test_existing_local_branch_is_reused_without_resetting_its_commits(self):
        self.manager.prepare_local_branch(3, "alice")
        self.git("commit", "--allow-empty", "-m", "本機修改")
        before = self.git("rev-parse", "HEAD")
        self.git("switch", "master")
        self.manager.prepare_local_branch(3, "alice")
        self.assertEqual(self.git("rev-parse", "HEAD"), before)

    def test_existing_remote_personal_branch_gets_correct_upstream(self):
        self.git("branch", "feature/3-bob")
        self.git("push", "origin", "feature/3-bob")
        self.git("branch", "-D", "feature/3-bob")
        state = self.manager.prepare_local_branch(3, "bob")
        self.assertEqual(state["tracking"], "origin/feature/3-bob")
        self.assertEqual(state["upload_status"], "synced")

    def test_dirty_work_is_kept_and_fetch_or_switch_never_runs(self):
        work = self.root / "unsaved.txt"
        work.write_text("尚未提交", encoding="utf-8")
        with mock.patch.object(self.manager, "_git", wraps=self.manager._git) as git, self.assertRaisesRegex(ValueError, "尚未提交"):
            self.manager.prepare_local_branch(3, "alice")
        self.assertFalse(any(call.args[0] in {"fetch", "switch"} for call in git.call_args_list))
        self.assertEqual(work.read_text(encoding="utf-8"), "尚未提交")
        self.assertEqual(self.git("branch", "--show-current"), "master")

    def test_upload_state_distinguishes_local_commits_and_saved_tracking_state(self):
        self.manager.prepare_local_branch(3, "alice")
        self.git("push", "-u", "origin", "feature/3-alice")
        self.assertEqual(self.manager.inspect()["upload_status"], "synced")
        self.git("commit", "--allow-empty", "-m", "尚未上傳")
        state = self.manager.inspect()
        self.assertEqual(state["upload_status"], "pending_push")
        self.assertEqual((state["ahead"], state["behind"]), (1, 0))

    def test_other_members_branch_is_not_reused_for_same_issue(self):
        self.manager.prepare_local_branch(3, "alice")
        alice = self.git("branch", "--show-current")
        self.manager.prepare_local_branch(3, "bob")
        self.assertNotEqual(self.git("branch", "--show-current"), alice)

    def test_subdirectory_and_wrong_tracking_are_rejected(self):
        nested = self.root / "nested"
        nested.mkdir()
        with self.assertRaisesRegex(ValueError, "Git 根目錄"):
            WorkflowManager(nested).prepare_local_branch(3, "alice")
        self.git("branch", "--track", "feature/3-alice", "origin/master")
        with self.assertRaisesRegex(ValueError, "追蹤其他"):
            self.manager.prepare_local_branch(3, "alice")
        self.assertEqual(self.git("branch", "--show-current"), "master")

    def test_non_repository_inspect_reports_error_instead_of_clean_or_uploaded(self):
        with tempfile.TemporaryDirectory() as other:
            state = WorkflowManager(Path(other)).inspect()
        self.assertIsNotNone(state["error"])
        self.assertIsNone(state["dirty"])
        self.assertEqual(state["upload_status"], "unknown")


if __name__ == "__main__":
    unittest.main()
