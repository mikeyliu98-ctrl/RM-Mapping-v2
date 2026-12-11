@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 --version >nul 2>nul
    if not errorlevel 1 (
        py -3.12 "..\bootstrap.py" --version v2.0 %*
        goto done
    )
)
where python >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.12 from python.org with Add Python to PATH enabled.
    pause
    exit /b 1
)
python "..\bootstrap.py" --version v2.0 %*
:done
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
