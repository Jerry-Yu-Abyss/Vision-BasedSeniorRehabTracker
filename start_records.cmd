@echo off
setlocal
cd /d "%~dp0"
if exist ".venvs\rehab-dev\Scripts\python.exe" (
    ".venvs\rehab-dev\Scripts\python.exe" -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 goto run_rehab_dev
)
if exist ".venvs\development\Scripts\python.exe" (
    ".venvs\development\Scripts\python.exe" -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 goto run_development
)
where python >nul 2>nul
if not errorlevel 1 (
    python -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 goto run_python
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 goto run_py
)
echo Python 3.10+ with Tcl/Tk was not found.
echo Create a Python 3.10+ environment in .venvs using the workbench or install Python with Tcl/Tk.
pause
exit /b 1

:run_rehab_dev
".venvs\rehab-dev\Scripts\python.exe" -m rehab_records gui %*
goto finished

:run_development
".venvs\development\Scripts\python.exe" -m rehab_records gui %*
goto finished

:run_python
python -m rehab_records gui %*
goto finished

:run_py
py -3 -m rehab_records gui %*

:finished
set "records_exit=%errorlevel%"
if not "%records_exit%"=="0" pause
exit /b %records_exit%
