@echo off
setlocal
cd /d "%~dp0"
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
echo Install Python with Tcl/Tk and add it to PATH, then try again.
pause
exit /b 1

:run_development
".venvs\development\Scripts\python.exe" -m devworkbench %*
goto finished

:run_python
python -m devworkbench %*
goto finished

:run_py
py -3 -m devworkbench %*

:finished
set "workbench_exit=%errorlevel%"
if not "%workbench_exit%"=="0" pause
exit /b %workbench_exit%
