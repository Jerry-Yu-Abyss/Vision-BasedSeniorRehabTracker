"""Real Tk view smoke tests; services are fake and no GitHub writes are made."""
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:
    tk = None

if tk is not None:
    from devworkbench.gui import WorkbenchApp


@unittest.skipIf(tk is None, "Tkinter is not installed; desktop smoke tests require Tk")
class WorkbenchGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only missing Tcl/display infrastructure skips these checks. A TclError
        # raised while building the actual application must still fail the test.
        try:
            probe = tk.Tk()
            probe.withdraw()
            probe.update_idletasks()
            probe.destroy()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"No usable Tk display/Tcl runtime: {exc}") from exc

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.issue = {"number": 8, "title": "製作開發工作台", "body": "測試工作說明", "url": "https://github.com/test/project/issues/8",
                      "state": "open", "status": "todo", "assignees": [], "labels": [], "updated_at": "2026-12-03T00:00:00Z",
                      "branches": [], "pull_requests": []}
        self.state = {"repository": "test/project", "default_branch": "master", "synced_at": "2026-12-03T00:00:00Z",
                      "stale": False, "sync_error": None,
                      "auth": {"authenticated": True, "source": "test", "login": "alice", "can_write": True},
                      "members": [{"id": "alice", "login": "alice", "display_name": "Alice", "assignable": True}],
                      "issues": [self.issue], "branches": [], "pull_requests": []}
        self.model_path = self.root / ".models" / "pose-lite" / "pose.task"
        self.catalog = {"profiles": [{"id": "base", "title": "基礎環境", "description": "使用標準函式庫", "packages": [], "models": []}],
                        "models": [{"id": "pose-lite", "title": "Pose Lite", "path": str(self.model_path),
                                    "downloaded": True, "verified": True, "size_bytes": 123}],
                        "python_executable": "test-python"}
        self.base_env = {"name": "base", "path": str(self.root / ".venvs" / "base"),
                         "python_path": str(self.root / ".venvs" / "base" / "Scripts" / "python.exe"),
                         "exists": True, "status": "ready", "python_version": "3.13.5", "profile": "base", "models": [],
                         "packages": [{"name": "pip", "version": "25.3"}, {"name": "python-docx", "version": "1.2.0"}],
                         "managed": True, "error": None}
        self.github = mock.Mock()
        self.github.snapshot.side_effect = lambda: deepcopy(self.state)
        self.environment = mock.Mock()
        self.environment.catalog.side_effect = lambda: deepcopy(self.catalog)
        self.environment.list_environments.return_value = [deepcopy(self.base_env)]
        for patcher in (
            mock.patch("devworkbench.gui.GitHubService", return_value=self.github),
            mock.patch("devworkbench.gui.EnvironmentManager", return_value=self.environment),
            mock.patch.object(WorkbenchApp, "_load_local_git"),
            mock.patch("devworkbench.gui.read_history", return_value={"commits": [], "warning": None}),
            mock.patch("devworkbench.gui.messagebox.showerror"),
            mock.patch("devworkbench.gui.messagebox.showinfo"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = WorkbenchApp(self.root, auto_sync=False)
        self.app.withdraw()
        # Page creation should not launch automatic environment reads while the
        # test is inspecting its widgets; dedicated worker checks cover that path.
        self.app._env_loaded = True
        self.app.local_branch = "feature/8-development-workbench"
        self.app.local_dirty = False
        self.addCleanup(self.destroy_app)

    def destroy_app(self):
        self.app._closed = True
        for handle in self.app.tk.call("after", "info"):
            self.app.after_cancel(handle)
        self.app.destroy()

    @staticmethod
    def descendants(widget):
        yield widget
        for child in widget.winfo_children():
            yield from WorkbenchGuiTests.descendants(child)

    def pump_until_idle(self, timeout=3):
        deadline = time.monotonic() + timeout
        while self.app.busy and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.005)
        self.assertFalse(self.app.busy, "The background operation did not reach its main-thread completion handler")

    def test_four_pages_build_and_switch_without_service_writes(self):
        for page in ("board", "branches", "environment", "connection", "board"):
            with self.subTest(page=page):
                self.app.show_page(page)
                self.app.update_idletasks()
                self.assertEqual(self.app.current_page, page)
                self.assertTrue(self.app.page.winfo_children())
        self.github.sync.assert_not_called()
        self.github.update_issue.assert_not_called()
        self.github.create_branch.assert_not_called()
        self.environment.setup.assert_not_called()

    def test_commit_graph_shows_refs_merge_connections_and_selection_details(self):
        self.app._history_data = {'commits': [
            {'sha': 'a' * 40, 'parents': ['b' * 40, 'c' * 40], 'author': 'Tester', 'date': '2026-12-03',
             'refs': ['origin/master'], 'subject': 'Merge', 'message': 'Merge details'},
            {'sha': 'c' * 40, 'parents': ['b' * 40], 'author': 'Tester', 'date': '2026-12-03',
             'refs': ['feature/10-test'], 'subject': 'Feature', 'message': 'Feature details'},
            {'sha': 'b' * 40, 'parents': [], 'author': 'Tester', 'date': '2026-12-03',
             'refs': [], 'subject': 'Initial', 'message': 'Initial'}]}
        self.app.show_page('branches')
        view = self.app._history_view
        self.assertEqual(len(view.rows), 3)
        self.assertTrue(any(view.canvas.type(i) == 'line' for i in view.canvas.find_all()))
        texts = [view.canvas.itemcget(i, 'text') for i in view.canvas.find_all() if view.canvas.type(i) == 'text']
        self.assertIn('origin/master', texts)
        view.select(1)
        self.assertIn('c' * 40, view.detail.get('1.0', 'end'))
        self.assertIn('Feature details', view.detail.get('1.0', 'end'))
        self.app.geometry('1200x760')
        self.app.deiconify()
        self.app.update()
        self.app.update_idletasks()
        self.assertGreater(view.detail.winfo_height(), 60)
        self.assertGreater(view.canvas.winfo_height(), 100)
        self.app.withdraw()

    def test_global_verified_model_visible_for_base_environment(self):
        self.app.show_page("environment")
        self.app._accept_environments({"environments": [deepcopy(self.base_env)], "catalog": deepcopy(self.catalog)})
        self.app.update_idletasks()
        texts = []
        entry_values = []
        for widget in self.descendants(self.app._models_frame):
            if widget.winfo_class() == "Label":
                texts.append(str(widget.cget("text")))
            if widget.winfo_class() == "TEntry":
                entry_values.append(widget.get())
        self.assertTrue(any("已下載" in text and "已驗證" in text for text in texts), texts)
        self.assertIn(str(self.model_path), entry_values)
        self.assertEqual(self.app.environments[0]["models"], [])

    def test_drag_release_routes_status_and_member_assignment(self):
        self.app.show_page("board")
        cases = (("status", "in_progress", {"status": "in_progress"}),
                 ("assignee", "alice", {"assignee": "alice"}))
        for kind, value, expected in cases:
            with self.subTest(kind=kind):
                target = next(widget for widget, candidate_kind, candidate_value in self.app._drop_targets
                              if candidate_kind == kind and candidate_value == value)
                self.app._drag = {"widget": self.app.page, "issue": self.issue, "moved": True}
                with mock.patch.object(self.app, "_inside", side_effect=lambda widget, _x, _y: widget is target), \
                        mock.patch.object(self.app, "_change_issue") as change:
                    self.app._drag_release(SimpleNamespace(x_root=10, y_root=10))
                change.assert_called_once_with(self.issue, **expected)
                self.assertIsNone(self.app._drag)
        self.github.update_issue.assert_not_called()

    def test_worker_busy_gate_main_thread_callback_and_visible_error(self):
        main_thread = threading.get_ident()
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        observed = []
        def operation():
            worker = threading.get_ident()
            entered.set()
            if not release.wait(2):
                raise RuntimeError("Test operation was not released")
            return worker
        self.assertTrue(self.app._run_job("背景測試", operation,
                                          lambda worker: observed.append((worker, threading.get_ident()))))
        self.assertTrue(entered.wait(1))
        rejected = mock.Mock()
        self.assertFalse(self.app._run_job("重入測試", rejected))
        rejected.assert_not_called()
        release.set()
        self.pump_until_idle()
        self.assertEqual(len(observed), 1)
        self.assertNotEqual(observed[0][0], main_thread)
        self.assertEqual(observed[0][1], main_thread)
        def fail():
            raise ValueError("可見失敗訊息")
        with mock.patch("devworkbench.gui.messagebox.showerror") as error:
            self.assertTrue(self.app._run_job("失敗測試", fail))
            self.pump_until_idle()
        error.assert_called_once()
        self.assertIn("可見失敗訊息", self.app._last_error)
        self.assertIn("失敗", self.app._status_text.get())

    def test_selected_environment_displays_installed_versions_and_paths(self):
        self.app.show_page("environment")
        self.app._accept_environments({"environments": [deepcopy(self.base_env)], "catalog": deepcopy(self.catalog)})
        values = [tuple(self.app._packages_tree.item(item, "values")) for item in self.app._packages_tree.get_children()]
        self.assertIn(("python-docx", "1.2.0"), values)
        self.assertIn(("pip", "25.3"), values)
        self.assertIn(self.base_env["path"], self.app._env_path_text.get())
        self.assertIn(self.base_env["python_path"], self.app._python_path_text.get())

    def test_partial_snapshot_is_distinguished_from_offline_or_complete_sync(self):
        self.app.state.update(partial=True, stale=True, synced_at=None,
                              fetched_at="2026-12-03T02:56:00+08:00",
                              sync_error="目前是部分資料")
        self.app._update_header()
        self.app.show_page("board")
        self.assertIn("部分資料", self.app._sync_text.get())
        self.assertNotIn("已同步", self.app._sync_text.get())
        self.assertNotIn("離線快取", self.app._sync_text.get())
        texts = [str(w.cget("text")) for w in self.descendants(self.app._board_panel)
                 if w.winfo_class() == "Label"]
        self.assertTrue(any("僅顯示已取得的部分資料" in text for text in texts))


if __name__ == "__main__":
    unittest.main()
