@echo off
echo =======================================================
echo Starting Access Hub Full Stack (Web App + AI Pipeline)
echo =======================================================

cd /d "%~dp0"
set BUILDX_BAKE_ENTITLEMENTS_FS=0

call "%~dp0tools\ensure_docker.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)

call "%~dp0tools\compose_files.bat"

rem .env is the only source of settings. docker compose prefers a value left in this terminal
rem by an earlier session (e.g. a stale POSTGRES_HOST_PORT) over .env, so forget those first.
for /f "usebackq eol=# tokens=1 delims==" %%a in (".env") do set "%%a="

docker compose %COMPOSE_FILES% up -d --remove-orphans

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Startup failed. Please check the logs above.
    echo.
    pause
    exit /b %ERRORLEVEL%
)

set "USE_WEBCAM="
for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
    if "%%a"=="USE_WEBCAM" set "USE_WEBCAM=%%b"
)
if /i "%USE_WEBCAM%"=="true" (
    echo Starting webcam stream in a new window...
    start "Access Hub Webcam" "%~dp0webcam.bat"
)

echo.
docker compose %COMPOSE_FILES% ps
echo.
echo All services started successfully!
echo Web app:        https://localhost  (or http://localhost:3000)
echo RabbitMQ admin: http://localhost:15672  (RABBITMQ_USER / RABBITMQ_PASSWORD in .env)
echo.
pause
