@echo off
setlocal
cd /d "%~dp0"
if exist ".venvs\rehab-dev\Scripts\python.exe" (
    ".venvs\rehab-dev\Scripts\python.exe" -m rehab_records gui %*
    goto finished
)
if exist ".venvs\development\Scripts\python.exe" (
    ".venvs\development\Scripts\python.exe" -m rehab_records gui %*
    goto finished
)
echo Create a Python 3.10+ environment in .venvs using the workbench first.
pause
exit /b 1
:finished
set "records_exit=%errorlevel%"
if not "%records_exit%"=="0" pause
exit /b %records_exit%
