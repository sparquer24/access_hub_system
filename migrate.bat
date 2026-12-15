@echo off
echo =======================================================
echo Creating / updating the Access Hub database tables
echo =======================================================
REM Creates or updates every database table (flask db upgrade) without starting the app,
REM then checks the result (tools\check_db.py). Safe to run again: migrations that already
REM ran are skipped. All migrations run in one transaction, so if one fails the database
REM is left exactly as it was. New install: migrate.bat, then start.bat, then seed.bat

cd /d "%~dp0"
REM Skips buildx's permission prompt for Dockerfiles in a subfolder of the build context
set BUILDX_BAKE_ENTITLEMENTS_FS=0

call "%~dp0tools\ensure_docker.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)
call "%~dp0tools\compose_files.bat"

echo.
echo [1/4] Building the backend image (it carries the migrations)...
docker compose %COMPOSE_FILES% build backend
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Backend build failed. Please check the logs above.
    pause
    exit /b 1
)

echo.
echo [2/4] Starting accesshub-db...
docker compose %COMPOSE_FILES% up -d --wait accesshub-db
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] accesshub-db did not start. See: docker compose logs --tail 50 accesshub-db
    pause
    exit /b 1
)

echo.
echo [3/4] Running the migrations...
REM One-off backend container; its background jobs are switched off so it only migrates.
docker compose %COMPOSE_FILES% run --rm --no-deps -e CAMERA_HEALTH_SWEEP_SECONDS=0 -e EVENT_PAYMENT_SYNC_SECONDS=0 --entrypoint flask backend db upgrade
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] A migration failed ^(error above^). The database was not changed.
    pause
    exit /b 1
)

echo.
echo [4/4] Checking the tables...
docker compose %COMPOSE_FILES% run --rm --no-deps -T --entrypoint python backend - < tools\check_db.py
set STATUS=%ERRORLEVEL%

echo.
if %STATUS% EQU 0 (
    echo All tables are in place. Next: start.bat, then seed.bat ^(first install only^).
) else (
    echo [ERROR] The migrations ran but the check found problems ^(listed above^).
)
pause
exit /b %STATUS%
