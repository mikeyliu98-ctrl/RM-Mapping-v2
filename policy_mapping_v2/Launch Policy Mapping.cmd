@echo off
rem Windows: double-click to set up (first time) and open the policy mapping workflow.
setlocal
cd /d "%~dp0"
if exist ".venv-windows\Scripts\python.exe" (
    ".venv-windows\Scripts\python.exe" bootstrap.py %*
    goto done
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 --version >nul 2>nul
    if not errorlevel 1 (
        py -3.12 bootstrap.py %*
        goto done
    )
)
where python >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.12 from python.org with Add Python to PATH enabled.
    pause
    exit /b 1
)
python bootstrap.py %*
:done
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
