"""Environment management tests isolate every command, download and disk write."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
from urllib.error import URLError

from devworkbench.environment import EnvironmentManager, _safe_error


REPOSITORY = Path(__file__).resolve().parents[1]


class Download(io.BytesIO):
    def geturl(self):
        return "https://example.org/model.task"


class EnvironmentManagerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Windows runner TEMP may contain an 8.3 alias (RUNNER~1).
        # Match the canonical root used by EnvironmentManager.
        self.root = Path(temp.name).resolve()
        (self.root / "config").mkdir()
        self.manifest_path = self.root / "config" / "environments.json"
        self.manifest_path.write_bytes((REPOSITORY / "config" / "environments.json").read_bytes())
        self.manager = EnvironmentManager(self.root)
        self.commands = []

    def make_env(self, name="test", managed=True, profile="base"):
        folder = self.root / ".venvs" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "pyvenv.cfg").write_text("include-system-site-packages = false\n", encoding="utf-8")
        python = self.manager._python(folder)
        python.parent.mkdir(parents=True, exist_ok=True)
        python.touch()
        if managed:
            self.manager._write_metadata(name, {"managed": True, "profile": profile, "status": "ready", "models": []})
        return folder

    def fake_run(self, command, timeout=60):
        self.commands.append(command)
        if "venv" in command:
            folder = Path(command[-1])
            self.make_env(folder.name, managed=False)
            return ""
        if "-c" in command:
            folder = Path(command[0]).parent.parent
            return json.dumps({"prefix": str(folder), "base_prefix": str(self.root / "base-python"),
                               "version": "3.13.5", "site_packages": str(folder / "site-packages")})
        if "list" in command:
            return '[{"name":"pip","version":"25.3"},{"name":"python-docx","version":"1.2.0"}]'
        if "freeze" in command:
            return "pip==25.3\npython-docx==1.2.0\n"
        if "install" in command:
            return "Successfully installed python-docx-1.2.0\n"
        raise AssertionError(f"Unexpected command: {command}")

    def model_fixture(self, payload=b"verified model bytes"):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        model = manifest["models"][0]
        model.update(url="https://example.org/model.task", sha256=hashlib.sha256(payload).hexdigest(), size_bytes=len(payload))
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return model

    def test_catalog_reports_paths_profiles_and_download_state(self):
        result = self.manager.catalog()
        profiles = {profile["id"]: profile for profile in result["profiles"]}
        self.assertEqual(set(profiles), {"base", "documents", "rehab-web", "pose-cpu", "knee-video"})
        self.assertEqual(profiles["rehab-web"]["packages"], ["pywebview==6.2.1"])
        self.assertEqual(profiles["rehab-web"]["models"], [])
        self.assertEqual(result["python_executable"], sys.executable)
        self.assertEqual(result["environments_path"], str(self.root / ".venvs"))
        self.assertFalse(result["models"][0]["downloaded"])
        self.assertFalse(result["models"][0]["verified"])
        self.assertEqual(self.manager.list_environments(), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows 8.3 path aliases")
    def test_windows_short_root_refers_to_the_same_managed_directory(self):
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetShortPathNameW(str(self.root), buffer, len(buffer))
        if not length or length >= len(buffer) or buffer.value == str(self.root):
            self.skipTest("8.3 aliases are unavailable on this volume")
        manager = EnvironmentManager(Path(buffer.value))
        self.assertEqual(manager.root, self.root)
        self.assertEqual(manager.catalog()["environments_path"], str(self.root / ".venvs"))

    def test_base_setup_is_isolated_and_exports_packages(self):
        logs = []
        with mock.patch.object(self.manager, "_run", side_effect=self.fake_run):
            result = self.manager.setup("my-env", progress=logs.append)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["path"], str(self.root / ".venvs" / "my-env"))
        self.assertEqual(result["python_version"], "3.13.5")
        self.assertIn({"name": "pip", "version": "25.3"}, result["packages"])
        self.assertTrue(Path(result["freeze_path"]).read_text().startswith("pip==25.3"))
        self.assertEqual(sum("venv" in c for c in self.commands), 1)
        self.assertFalse(any("install" in c for c in self.commands))
        self.assertTrue(any("隔離" in line for line in logs))

    def test_setup_is_idempotent_and_pip_uses_venv_only(self):
        with mock.patch.object(self.manager, "_run", side_effect=self.fake_run):
            self.manager.setup("docs", "documents")
            self.manager.setup("docs", "documents")
        self.assertEqual(sum("venv" in c for c in self.commands), 1)
        installs = [c for c in self.commands if "install" in c]
        self.assertEqual(len(installs), 2)
        for command in installs:
            self.assertEqual(command[0], str(self.manager._python(self.root / ".venvs" / "docs")))
            self.assertIn("--isolated", command)
            self.assertIn("--only-binary=:all:", command)
            self.assertIn("python-docx==1.2.0", command)

    def test_unmanaged_venv_can_be_viewed_but_not_modified(self):
        self.make_env(managed=False)
        with mock.patch.object(self.manager, "_run", side_effect=self.fake_run):
            result = self.manager.inspect("test")
            self.assertEqual(result["status"], "unmanaged")
            self.assertTrue(result["packages"])
            with self.assertRaisesRegex(ValueError, "不是本工具建立"):
                self.manager.setup("test")
        self.assertFalse(self.manager._metadata_path("test").exists())
        self.assertFalse(any("install" in c for c in self.commands))

    def test_invalid_names_and_unknown_profile_rejected_before_mutation(self):
        for name in ("../escape", "a/b", "a\\b", "A", "", "con", "lpt1", "x" * 49):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.manager.setup(name)
        with self.assertRaises(ValueError):
            self.manager.setup("test", "unknown")
        self.assertFalse((self.root / ".venvs").exists())
        self.assertFalse((self.root / ".workbench").exists())

    def test_symlink_directory_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        try:
            (self.root / ".venvs").symlink_to(outside, target_is_directory=True)
        except OSError:
            # Windows may require an elevated token to create symlinks; still
            # exercise the rejection branch without requesting elevation.
            with mock.patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaisesRegex(ValueError, "符號連結"):
                    self.manager.setup("test")
            self.assertEqual(list(outside.iterdir()), [])
            return
        with self.assertRaisesRegex(ValueError, "符號連結"):
            self.manager.setup("test")
        self.assertEqual(list(outside.iterdir()), [])

    def test_interpreter_prefix_must_match_isolated_environment(self):
        folder = self.make_env()
        output = json.dumps({"prefix": str(self.root), "base_prefix": str(self.root),
                             "version": "3.13.5", "site_packages": str(self.root / "global")})
        with mock.patch.object(self.manager, "_run", return_value=output):
            result = self.manager.inspect("test")
        self.assertEqual(result["status"], "invalid")
        self.assertIn("隔離", result["error"])
        (folder / "pyvenv.cfg").write_text("include-system-site-packages = true\n")
        with mock.patch.object(self.manager, "_run") as run:
            result = self.manager.inspect("test")
        run.assert_not_called()
        self.assertEqual(result["status"], "invalid")

    def test_package_command_injection_rejected_in_manifest(self):
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        data["profiles"][0]["packages"] = ["--index-url=https://example.org"]
        self.manifest_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "套件"):
            self.manager.catalog()

    def test_download_checks_hash_size_and_reuses_verified_file(self):
        payload = b"verified model bytes"
        model = self.model_fixture(payload)
        logs = []
        with mock.patch("devworkbench.environment.urlopen", return_value=Download(payload)) as request:
            result = self.manager.download_model(model["id"], logs.append)
        self.assertTrue(result["downloaded"])
        self.assertTrue(result["verified"])
        self.assertEqual(Path(result["path"]).read_bytes(), payload)
        self.assertTrue(any("SHA256" in line for line in logs))
        self.assertEqual(request.call_count, 1)
        with mock.patch("devworkbench.environment.urlopen") as request:
            again = self.manager.download_model(model["id"])
        request.assert_not_called()
        self.assertEqual(result, again)
        self.assertFalse(list((self.root / ".models").rglob("*.part")))

    def test_failed_model_download_preserves_existing_file_and_cleans_partial(self):
        model = self.model_fixture()
        target = self.manager._model_path(model)
        target.parent.mkdir(parents=True)
        target.write_bytes(b"previous bytes")
        for incoming in (b"wrong hash same size!", b"too small", b"too much content" * 20):
            with self.subTest(incoming=incoming):
                with mock.patch("devworkbench.environment.urlopen", return_value=Download(incoming)):
                    with self.assertRaises(ValueError):
                        self.manager.download_model(model["id"])
                self.assertEqual(target.read_bytes(), b"previous bytes")
                self.assertFalse(target.with_name(target.name + ".part").exists())

    def test_network_failure_is_retryable_and_releases_lock(self):
        model = self.model_fixture()
        with mock.patch("devworkbench.environment.urlopen", side_effect=URLError("offline")):
            with self.assertRaises(ValueError):
                self.manager.download_model(model["id"])
        with mock.patch("devworkbench.environment.urlopen", return_value=Download(b"verified model bytes")):
            self.assertTrue(self.manager.download_model(model["id"])["verified"])

    def test_operations_share_lock_across_manager_instances(self):
        other = EnvironmentManager(self.root)
        self.manager._lock.acquire()
        try:
            with self.assertRaisesRegex(ValueError, "進行中"):
                other.setup("test")
            with self.assertRaisesRegex(ValueError, "進行中"):
                other.download_model("pose-landmarker-lite")
        finally:
            self.manager._lock.release()

    def test_install_failure_is_recorded_and_retry_does_not_clear_environment(self):
        def fail_install(command, timeout=60):
            if "install" in command:
                raise ValueError("download failed")
            return self.fake_run(command, timeout)
        with mock.patch.object(self.manager, "_run", side_effect=fail_install):
            with self.assertRaisesRegex(ValueError, "download failed"):
                self.manager.setup("docs", "documents")
        self.assertEqual(self.manager._read_metadata("docs")["status"], "failed")
        with mock.patch.object(self.manager, "_run", side_effect=self.fake_run):
            result = self.manager.setup("docs", "documents")
        self.assertEqual(result["status"], "ready")
        self.assertEqual(sum("venv" in c for c in self.commands), 1)

    def test_run_uses_argv_and_timeout_and_redacts_error_credentials(self):
        response = SimpleNamespace(returncode=1, stdout="", stderr="https://alice:secret@example.org ghp_abcdefghijklmnop")
        with mock.patch("devworkbench.environment.subprocess.run", return_value=response) as run:
            with self.assertRaises(ValueError) as caught:
                self.manager._run(["python", "-V"], timeout=12)
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("ghp_abcdefghijklmnop", str(caught.exception))
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertEqual(run.call_args.kwargs["timeout"], 12)
        with mock.patch("devworkbench.environment.subprocess.run", side_effect=subprocess.TimeoutExpired(["python"], 1)):
            with self.assertRaisesRegex(ValueError, "超過"):
                self.manager._run(["python"])


if __name__ == "__main__":
    unittest.main()
