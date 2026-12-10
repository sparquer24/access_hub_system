@echo off
echo =======================================================
echo Seeding Access Hub database (roles, orgs, users, cameras)
echo =======================================================
REM Run once after the first start.bat (the backend creates the schema itself).
REM Login passwords: SEED_SUPERADMIN_PASSWORD / SEED_USER_PASSWORD in .env,
REM or the random ones printed below when those are empty.

cd /d "%~dp0"
docker compose exec backend python manage.py seed-all

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Seeding failed. Is the stack running? Try start.bat first.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Seeding complete. Log in at https://localhost
pause
