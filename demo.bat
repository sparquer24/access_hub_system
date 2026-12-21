@echo off
setlocal
cd /d "%~dp0"
set "DEMO_PYTHON=python"
if exist "%USERPROFILE%\anaconda3\python.exe" set "DEMO_PYTHON=%USERPROFILE%\anaconda3\python.exe"
if exist ".venv\Scripts\python.exe" set "DEMO_PYTHON=.venv\Scripts\python.exe"
"%DEMO_PYTHON%" tools\onboard_demo.py
if errorlevel 1 (
    echo Please review the test output above.
    pause
    exit /b 1
)
start "" "demo-results\index.html"
