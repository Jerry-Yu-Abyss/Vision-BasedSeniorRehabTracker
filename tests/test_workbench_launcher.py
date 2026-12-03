"""Exercise the Windows batch entry point rather than only Python imports."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "Windows batch launcher")
class WorkbenchLauncherTests(unittest.TestCase):
    def test_checkout_keeps_windows_line_endings(self):
        data = (ROOT / "start_workbench.cmd").read_bytes()
        self.assertIn(b"\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_cmd_launches_from_a_different_directory_with_spaces_and_unicode(self):
        # A normal checkout may live under a Chinese Windows user/project path.
        with tempfile.TemporaryDirectory(prefix="workbench 啟動測試 ") as temporary:
            target = Path(temporary) / "專案 folder"
            target.mkdir()
            # The launcher returns canonical paths, including expansion of
            # Windows runner TEMP aliases such as RUNNER~1.
            target = target.resolve()
            shutil.copyfile(ROOT / "start_workbench.cmd", target / "start_workbench.cmd")
            shutil.copytree(ROOT / "devworkbench", target / "devworkbench",
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "config", target / "config")
            team = target / "docs" / "collaboration"
            team.mkdir(parents=True)
            shutil.copyfile(ROOT / "docs/collaboration/team.json", team / "team.json")
            env = dict(os.environ, PYTHONUTF8="1")
            # Make the test's Python available without depending on the runner's
            # global PATH, then exercise the launcher's real interpreter check.
            env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
            result = subprocess.run(
                f'cmd.exe /d /s /c ""{target / "start_workbench.cmd"}" --check"',
                cwd=temporary, env=env, input="", capture_output=True,
                encoding="utf-8", errors="replace", timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("not recognized", result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(Path(data["repository_path"]), target)
            self.assertIn("base", data["profiles"])


if __name__ == "__main__":
    unittest.main()
