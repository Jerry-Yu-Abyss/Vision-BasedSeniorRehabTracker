"""Launch an installed Windows Camo app without installing or pairing devices."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


def launch_camo():
    if sys.platform != 'win32':
        raise RuntimeError('此啟動按鈕目前支援 Windows；請手動開啟 Camo Studio 後接續分析')
    # Traditional desktop installations expose a Start Menu shortcut. Let
    # Windows resolve it; do not guess a version-specific executable path.
    for variable in ('APPDATA', 'PROGRAMDATA'):
        base = os.environ.get(variable)
        if base:
            menu = Path(base) / 'Microsoft/Windows/Start Menu/Programs'
            if menu.is_dir():
                for shortcut in menu.rglob('Camo Studio.lnk'):
                    if shortcut.is_file():
                        os.startfile(str(shortcut))
                        return '已送出 Camo Studio 啟動要求'
    windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    powershell = windows / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = "Get-StartApps | Where-Object { $_.Name -eq 'Camo Studio' } | Select-Object -ExpandProperty AppID | ConvertTo-Json -Compress"
    try:
        result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=15, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        ids = json.loads(result.stdout.strip()) if result.stdout.strip() else []
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise RuntimeError('無法查詢 Camo 安裝資訊；請從開始選單手動開啟 Camo Studio 後重試') from error
    if isinstance(ids, str):
        ids = [ids]
    if isinstance(ids, list):
        for app_id in ids:
            if isinstance(app_id, str) and re.fullmatch(r'ReincubateLtd\.CamoStudio_[A-Za-z0-9]+!App', app_id, re.I):
                subprocess.Popen([str(windows / 'explorer.exe'), 'shell:AppsFolder\\' + app_id])
                return '已送出 Camo Studio 啟動要求'
    raise RuntimeError('找不到已安裝的 Camo Studio；請先安裝或從開始選單手動開啟，再接續分析')
