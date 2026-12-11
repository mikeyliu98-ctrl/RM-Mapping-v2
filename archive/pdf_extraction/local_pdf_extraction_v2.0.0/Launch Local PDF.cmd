@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
if defined LOCAL_PDF_PYTHON (
  set "LOCAL_PDF_RUNNER=%LOCAL_PDF_PYTHON%"
) else if exist "%USERPROFILE%\offline-llm\.venv\Scripts\python.exe" (
  set "LOCAL_PDF_RUNNER=%USERPROFILE%\offline-llm\.venv\Scripts\python.exe"
) else if exist "%CD%\.venv-windows\Scripts\python.exe" (
  set "LOCAL_PDF_RUNNER=%CD%\.venv-windows\Scripts\python.exe"
) else (
  set "LOCAL_PDF_RUNNER=python"
)
"%LOCAL_PDF_RUNNER%" -m local_pdf_extraction --version
if errorlevel 1 goto failed
if /i "%~1"=="--setup" (
  "%LOCAL_PDF_RUNNER%" -m pip install -r "%CD%\local_pdf_extraction\requirements.txt"
  if errorlevel 1 goto failed
)
"%LOCAL_PDF_RUNNER%" -m local_pdf_extraction.launch
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Local PDF launcher failed. Check the package version and Python environment above.
echo To install dependencies explicitly, run this launcher with --setup.
pause
exit /b 1
