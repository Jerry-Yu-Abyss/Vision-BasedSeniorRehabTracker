@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if not errorlevel 1 (
    python -m devworkbench
    if errorlevel 1 pause
    exit /b
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -m devworkbench
    if errorlevel 1 pause
    exit /b
)
echo 找不到 Python。請先安裝含 Tcl/Tk 的 Python 3.10 以上版本。
echo 安裝時請勾選 Add Python to PATH，再重新開啟此程式。
pause
exit /b 1
