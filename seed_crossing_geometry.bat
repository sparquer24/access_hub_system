@echo off
echo =======================================================
echo Seeding Access Hub crossing geometry (lines, zones, walks)
echo =======================================================

cd /d "%~dp0"
docker compose exec backend python manage.py seed-crossing-geometry

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Crossing geometry seeding failed. Is the stack running? Try start.bat first.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Crossing geometry seeding complete.
pause
