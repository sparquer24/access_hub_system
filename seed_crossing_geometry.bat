@echo off
echo =======================================================
echo Seeding Access Hub crossing geometry (lines, zones, walks)
echo =======================================================

REM Usage: seed_crossing_geometry.bat [--org Nettlinx] [--in-camera "Gate In"] [--out-camera "Gate Out"]
REM Without --org it seeds the "nikki" organization.
cd /d "%~dp0"
docker compose exec backend python manage.py seed-crossing-geometry %*

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Crossing geometry seeding failed. Is the stack running? Try start.bat first.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Crossing geometry seeding complete.
pause
