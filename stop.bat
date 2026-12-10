@echo off
echo Stopping Access Hub Full Stack...
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
    echo Docker is not running, so no Access Hub containers are running either.
    pause
    exit /b 0
)

docker compose down
if errorlevel 1 (
    echo.
    echo [ERROR] Stopping failed. Please check the logs above.
    echo.
    pause
    exit /b 1
)
echo All services stopped cleanly.
pause
