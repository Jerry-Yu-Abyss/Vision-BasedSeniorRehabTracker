@echo off
setlocal
cd /d "%~dp0"
if exist ".venvs\rehab-web\Scripts\python.exe" (
    ".venvs\rehab-web\Scripts\python.exe" -m rehab_records web
    goto finished
)
if exist ".venvs\rehab-dev\Scripts\python.exe" (
    ".venvs\rehab-dev\Scripts\python.exe" -m rehab_records web
    goto finished
)
python -m rehab_records web

:finished
set "records_exit=%errorlevel%"
if not "%records_exit%"=="0" pause
exit /b %records_exit%
