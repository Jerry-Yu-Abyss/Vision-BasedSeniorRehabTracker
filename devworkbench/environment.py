"""Isolated, local environment and verified model management for the workbench."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
from typing import Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


Progress = Callable[[str], None] | None
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}\Z")
REQUIREMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:==[A-Za-z0-9][A-Za-z0-9_.+!-]*)?\Z")
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_LOCK = threading.Lock()


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _emit(progress: Progress, text: str) -> None:
    if progress:
        progress(text)


def _safe_error(text: str) -> str:
    text = re.sub(r"(https?://)[^\s/@]+:[^\s/@]+@", r"\1[已隱藏認證]@", text)
    text = re.sub(r"\b(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)\b", "[已隱藏權杖]", text)
    return text[-2200:]


class EnvironmentManager:
    """All managed writes stay in .venvs, .models and .workbench beneath root."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError("專案根目錄不存在")
        with _LOCKS_LOCK:
            self._lock = _LOCKS.setdefault(str(self.root), threading.Lock())

    def _name(self, value: str) -> str:
        reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
        if not isinstance(value, str) or not NAME.fullmatch(value) or value in reserved:
            raise ValueError("名稱只可包含小寫英數字、底線與連字號，長度 1–48 字")
        return value

    def _storage(self, kind: str, name: str | None = None) -> Path:
        folder = self.root / kind
        target = folder / self._name(name) if name is not None else folder
        if folder.is_symlink() or target.is_symlink():
            raise ValueError("管理目錄不可使用符號連結")
        if not target.resolve().is_relative_to(self.root):
            raise ValueError("管理路徑不可超出專案目錄")
        return target

    def _metadata_path(self, name: str) -> Path:
        base = self._storage(".workbench") / "environments"
        if base.is_symlink():
            raise ValueError("環境紀錄目錄不可使用符號連結")
        path = base / f"{self._name(name)}.json"
        if path.is_symlink():
            raise ValueError("環境紀錄不可使用符號連結")
        return path

    def _read_metadata(self, name: str) -> dict:
        path = self._metadata_path(name)
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("無法讀取環境管理紀錄") from exc
        if not isinstance(value, dict):
            raise ValueError("環境管理紀錄格式無效")
        return value

    def _write_metadata(self, name: str, data: dict) -> None:
        path = self._metadata_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        if temporary.is_symlink():
            raise ValueError("環境暫存紀錄不可使用符號連結")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)

    def _manifest(self) -> dict:
        path = self.root / "config" / "environments.json"
        try:
            manifest = json.loads(path.read_text(encoding="utf-8-sig"))
            if manifest["schema_version"] != 1:
                raise ValueError("不支援的環境設定版本")
            profiles = manifest["profiles"]
            models = manifest["models"]
            if not isinstance(profiles, list) or not isinstance(models, list):
                raise ValueError("設定中的 profiles / models 必須為陣列")
            model_ids, profile_ids = set(), set()
            for model in models:
                key = self._name(model["id"])
                if key in model_ids:
                    raise ValueError("模型 ID 重複")
                model_ids.add(key)
                filename = model["filename"]
                if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", filename):
                    raise ValueError("模型檔名無效")
                parsed = urlsplit(model["url"])
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError("模型來源必須是無認證資訊的 HTTPS 網址")
                if not re.fullmatch(r"[0-9a-f]{64}", model["sha256"]):
                    raise ValueError("模型 SHA256 無效")
                if type(model["size_bytes"]) is not int or model["size_bytes"] <= 0:
                    raise ValueError("模型大小必須為正整數")
            for profile in profiles:
                key = self._name(profile["id"])
                if key in profile_ids:
                    raise ValueError("安裝方案 ID 重複")
                profile_ids.add(key)
                if not isinstance(profile["packages"], list) or any(not isinstance(x, str) or not REQUIREMENT.fullmatch(x) for x in profile["packages"]):
                    raise ValueError("套件需使用套件名稱或 name==version，不可指定命令、檔案或網址")
                if not isinstance(profile["models"], list) or any(x not in model_ids for x in profile["models"]):
                    raise ValueError("方案引用未登錄的模型")
            return manifest
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("無法讀取有效的 config/environments.json") from exc

    def _model_definition(self, model_id: str) -> dict:
        self._name(model_id)
        for model in self._manifest()["models"]:
            if model["id"] == model_id:
                return model
        raise ValueError("未登錄的模型")

    def _model_path(self, model: dict) -> Path:
        path = self._storage(".models", model["id"]) / model["filename"]
        if path.is_symlink():
            raise ValueError("模型檔案不可使用符號連結")
        return path

    def _model_info(self, model: dict) -> dict:
        path = self._model_path(model)
        exists = path.is_file()
        size = path.stat().st_size if exists else 0
        verified = False
        if exists and size == model["size_bytes"]:
            with path.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else self._digest(source)
            verified = digest == model["sha256"]
        return {"id": model["id"], "title": model["title"], "path": str(path), "downloaded": exists,
                "verified": verified, "size_bytes": size, "expected_size_bytes": model["size_bytes"],
                "sha256": model["sha256"], "url": model["url"]}

    @staticmethod
    def _digest(source) -> str:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()

    def catalog(self) -> dict:
        manifest = self._manifest()
        return {"profiles": manifest["profiles"], "models": [{**m, **self._model_info(m)} for m in manifest["models"]],
                "python_executable": sys.executable, "python_version": sys.version.split()[0],
                "environments_path": str(self._storage(".venvs")), "models_path": str(self._storage(".models")),
                "manifest_path": str(self.root / "config" / "environments.json")}

    def _run(self, command: list[str], timeout: int = 60) -> str:
        try:
            result = subprocess.run(command, cwd=self.root, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=timeout, shell=False,
                                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"操作超過 {timeout} 秒；可檢查網路後重新執行") from exc
        except OSError as exc:
            raise ValueError("無法執行 Python；請檢查直譯器與環境路徑") from exc
        if result.returncode:
            message = _safe_error((result.stderr or result.stdout or "沒有錯誤輸出").strip())
            raise ValueError(f"環境操作失敗：{message}")
        return result.stdout

    def _python(self, folder: Path) -> Path:
        return folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

    def _verify(self, folder: Path) -> dict:
        cfg = folder / "pyvenv.cfg"
        if cfg.is_symlink() or not cfg.is_file():
            raise ValueError("此路徑不是完整的虛擬環境（缺少 pyvenv.cfg）")
        settings = cfg.read_text(encoding="utf-8")
        if not re.search(r"(?im)^include-system-site-packages\s*=\s*false\s*$", settings):
            raise ValueError("環境必須關閉系統套件共用，避免更動全域環境")
        python = self._python(folder)
        if not python.is_file():
            raise ValueError("虛擬環境缺少 Python 直譯器")
        output = self._run([str(python), "-I", "-c",
                            "import json,sys,sysconfig; print(json.dumps({'prefix':sys.prefix,'base_prefix':sys.base_prefix,'version':sys.version.split()[0],'site_packages':sysconfig.get_path('purelib')}))"])
        try:
            info = json.loads(output)
            prefix = Path(info["prefix"]).resolve()
            if prefix != folder.resolve() or prefix == Path(info["base_prefix"]).resolve():
                raise ValueError("直譯器沒有正確使用隔離虛擬環境")
            if not Path(info["site_packages"]).resolve().is_relative_to(folder.resolve()):
                raise ValueError("套件目錄超出虛擬環境")
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError("無法驗證虛擬環境直譯器") from exc
        return info

    def inspect(self, name: str) -> dict:
        folder = self._storage(".venvs", name)
        metadata = self._read_metadata(name)
        result = {"name": name, "path": str(folder), "python_path": str(self._python(folder)),
                  "exists": folder.is_dir(), "status": "missing", "python_version": None,
                  "packages": [], "models": [], "profile": metadata.get("profile"),
                  "managed": bool(metadata.get("managed")), "error": None,
                  "freeze_path": metadata.get("freeze_path"),
                  "activate_command": f'& "{folder / "Scripts" / "Activate.ps1"}"' if sys.platform == "win32" else f'. "{folder / "bin" / "activate"}"'}
        models = {m["id"]: m for m in self._manifest()["models"]}
        result["models"] = [self._model_info(models[key]) for key in metadata.get("models", []) if key in models]
        if not folder.exists():
            return result
        try:
            info = self._verify(folder)
            raw = self._run([str(self._python(folder)), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "list", "--format=json"])
            packages = json.loads(raw)
            if not isinstance(packages, list) or any(not isinstance(p, dict) or not isinstance(p.get("name"), str) or not isinstance(p.get("version"), str) for p in packages):
                raise ValueError("pip 套件清單格式無效")
            result.update(python_version=info["version"], site_packages=info["site_packages"],
                          packages=sorted(({"name": p["name"], "version": p["version"]} for p in packages), key=lambda p: p["name"].lower()),
                          status=metadata.get("status", "ready") if metadata.get("managed") else "unmanaged")
            result["error"] = metadata.get("error")
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            result.update(status="invalid", error=_safe_error(str(exc)))
        return result

    def list_environments(self) -> list[dict]:
        folder = self._storage(".venvs")
        if not folder.exists():
            return []
        result = []
        for child in sorted(folder.iterdir(), key=lambda p: p.name):
            if child.is_dir() and NAME.fullmatch(child.name):
                try:
                    result.append(self.inspect(child.name))
                except ValueError as exc:
                    result.append({"name": child.name, "path": str(child), "python_path": str(self._python(child)),
                                   "exists": True, "status": "invalid", "python_version": None, "packages": [], "models": [],
                                   "managed": False, "error": str(exc), "activate_command": ""})
        return result

    def _download(self, model_id: str, progress: Progress) -> dict:
        model = self._model_definition(model_id)
        current = self._model_info(model)
        if current["verified"]:
            _emit(progress, f"模型 {model['title']} 已存在且 SHA256 正確，略過下載。")
            return current
        target = self._model_path(model)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        if partial.is_symlink():
            raise ValueError("模型暫存檔不可使用符號連結")
        expected = model["size_bytes"]
        _emit(progress, f"開始下載 {model['title']}（{expected:,} bytes）。")
        try:
            request = Request(model["url"], headers={"User-Agent": "SeniorRehabWorkbench/1.0"})
            with urlopen(request, timeout=60) as response, partial.open("wb") as output:
                if urlsplit(response.geturl()).scheme != "https":
                    raise ValueError("模型下載重新導向非 HTTPS 來源，已停止")
                total, digest, last_percent = 0, hashlib.sha256(), -1
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > expected:
                        raise ValueError("模型下載大小超出設定，檔案未套用")
                    output.write(chunk)
                    digest.update(chunk)
                    percent = int(total * 100 / expected)
                    if percent // 10 > last_percent // 10:
                        _emit(progress, f"下載 {model['title']}：{percent}%（{total:,}/{expected:,} bytes）")
                        last_percent = percent
            if total != expected or digest.hexdigest() != model["sha256"]:
                raise ValueError("模型大小或 SHA256 校驗失敗，保留原有模型，可重試下載")
            partial.replace(target)
            _emit(progress, f"模型下載完成，SHA256 驗證通過：{target}")
            return self._model_info(model)
        except (OSError, ValueError) as exc:
            raise ValueError(_safe_error(str(exc))) from exc
        finally:
            if partial.exists() and not partial.is_symlink():
                partial.unlink()

    def download_model(self, model_id: str, progress: Progress = None) -> dict:
        if not self._lock.acquire(blocking=False):
            raise ValueError("目前有環境或模型操作進行中，請完成後再試")
        try:
            return self._download(model_id, progress)
        finally:
            self._lock.release()

    def setup(self, name: str, profile: str = "base", download_models: bool = True, progress: Progress = None) -> dict:
        folder = self._storage(".venvs", name)
        profiles = {p["id"]: p for p in self._manifest()["profiles"]}
        if profile not in profiles:
            raise ValueError("未登錄的安裝方案")
        selected = profiles[profile]
        if not self._lock.acquire(blocking=False):
            raise ValueError("目前有環境或模型操作進行中，請完成後再試")
        metadata = {}
        try:
            metadata = self._read_metadata(name)
            if folder.exists() and not metadata.get("managed"):
                raise ValueError("此環境不是本工具建立，僅提供檢視；請使用新的環境名稱")
            metadata = {**metadata, "managed": True, "name": name, "profile": profile,
                        "status": "installing", "models": selected["models"], "packages_requested": selected["packages"],
                        "updated_at": _stamp(), "error": None}
            self._write_metadata(name, metadata)
            if not (folder / "pyvenv.cfg").is_file():
                _emit(progress, f"建立隔離虛擬環境：{folder}")
                self._run([sys.executable, "-I", "-m", "venv", "--copies", str(folder)], timeout=180)
            self._verify(folder)
            python = str(self._python(folder))
            if selected["packages"]:
                _emit(progress, "下載並安裝選定套件（可能需要數分鐘）：" + ", ".join(selected["packages"]))
                output = self._run([python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
                                    "install", "--no-input", "--only-binary=:all:", *selected["packages"]], timeout=900)
                for line in _safe_error(output).splitlines()[-10:]:
                    _emit(progress, line)
            else:
                _emit(progress, "基礎方案不需要額外套件，保留環境內的 pip。")
            if download_models:
                for key in selected["models"]:
                    self._download(key, progress)
            freeze = self._run([python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "freeze", "--all"])
            freeze_path = self._metadata_path(name).with_suffix(".freeze.txt")
            if freeze_path.is_symlink():
                raise ValueError("套件版本紀錄不可使用符號連結")
            freeze_path.write_text(freeze, encoding="utf-8")
            metadata.update(status="ready", updated_at=_stamp(), freeze_path=str(freeze_path))
            self._write_metadata(name, metadata)
            _emit(progress, f"環境已就緒：{folder}")
            result = self.inspect(name)
            if result["status"] != "ready":
                raise ValueError(result.get("error") or "環境驗證未通過")
            result["freeze_path"] = str(freeze_path)
            return result
        except (ValueError, OSError) as exc:
            if metadata.get("managed"):
                metadata.update(status="failed", error=_safe_error(str(exc)), updated_at=_stamp())
                self._write_metadata(name, metadata)
            raise ValueError(_safe_error(str(exc))) from exc
        finally:
            self._lock.release()
