"""Run with python -m devworkbench; no third-party GUI packages required."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description="專題開發工作台：GitHub 看板與環境管理")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="包含專案設定的本機 Git checkout")
    parser.add_argument("--check", action="store_true", help="檢查啟動設定，不開啟視窗或變更遠端")
    args = parser.parse_args(argv)
    root = args.repo_root.resolve()
    if not (root / "docs" / "collaboration" / "team.json").is_file():
        parser.error("找不到專案組員設定，請在完整的專案 checkout 啟動")
    try:
        import tkinter
        from .environment import EnvironmentManager
        if args.check:
            catalog = EnvironmentManager(root).catalog()
            print(json.dumps({"python": sys.executable, "tk_version": tkinter.TkVersion,
                              "repository_path": str(root),
                              "profiles": [p["id"] for p in catalog["profiles"]]}, ensure_ascii=False, indent=2))
            return 0
        from .gui import WorkbenchApp
        app = WorkbenchApp(root)
        app.mainloop()
    except ImportError as exc:
        parser.exit(1, f"無法啟動：{exc}\n請安裝含 Tkinter 的 Python 3.10+（Windows 官方安裝程式可選 Tcl/Tk）。\n")
    except (ValueError, OSError, tkinter.TclError) as exc:
        parser.exit(1, f"無法啟動工作台：{exc}\n")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
