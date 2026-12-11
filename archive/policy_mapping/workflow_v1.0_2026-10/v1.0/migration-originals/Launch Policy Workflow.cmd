@echo off
setlocal
rem Resolve from this file, so spaces and the VS Code working directory are safe.
if exist "%~dp0..\.venv-windows\Scripts\python.exe" (
    "%~dp0..\.venv-windows\Scripts\python.exe" "%~dp0windows_launch.py" %*
    goto :finished
)
py -3.12 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if not errorlevel 1 (
    py -3.12 "%~dp0windows_launch.py" %*
    goto :finished
)
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0windows_launch.py" %*
    goto :finished
)
python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if not errorlevel 1 (
    python "%~dp0windows_launch.py" %*
    goto :finished
)
echo Python 3.12 or newer was not found.
echo Install Python for Windows with the Python launcher or Add Python to PATH enabled.
echo Then run this launcher again.
pause
exit /b 1

:finished
set "WORKFLOW_EXIT_CODE=%errorlevel%"
if not "%WORKFLOW_EXIT_CODE%"=="0" pause
exit /b %WORKFLOW_EXIT_CODE%
