@echo off
echo =======================================================
echo Checking the Access Hub database
echo =======================================================
REM Checks the database matches the backend code (migration version, every table and
REM column the app uses, whether seed data is there yet). Read-only. Run it after the
REM first start, before seed.bat. Works even when the backend keeps restarting: it uses
REM a one-off backend container (tools\check_db.py).

cd /d "%~dp0"
docker compose run --rm --no-deps -T --entrypoint python backend - < tools\check_db.py
set STATUS=%ERRORLEVEL%

echo.
if %STATUS% EQU 0 (
    echo Database is complete.
) else if %STATUS% EQU 1 (
    echo [ERROR] The database is not complete. See why the backend stopped with:
    echo         docker compose logs --tail 80 backend
) else (
    echo [ERROR] Could not check the database. Is accesshub-db running? ^(docker compose ps^)
)
pause
exit /b %STATUS%
