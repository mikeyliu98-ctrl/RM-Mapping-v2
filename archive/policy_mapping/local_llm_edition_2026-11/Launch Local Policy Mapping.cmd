@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap-windows.ps1" %*
set "RESULT=%errorlevel%"
if not "%RESULT%"=="0" (
    echo.
    echo Launch stopped with exit code %RESULT%. See the error above.
    pause
)
exit /b %RESULT%
