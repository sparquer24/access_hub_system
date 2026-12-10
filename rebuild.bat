@echo off
echo =======================================================
echo Rebuilding Access Hub application and pipeline images
echo =======================================================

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
set "SERVICES=backend frontend qdrant_api camera_manager object_detector face_recognizer"
echo Building %SERVICES% ...
docker compose %COMPOSE_FILES% build %SERVICES%

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Build failed. Please check the logs above.
    echo.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Restarting the stack with the new images...
docker compose %COMPOSE_FILES% up -d --remove-orphans

echo.
docker compose %COMPOSE_FILES% ps
echo.
echo Rebuild complete!
echo Web app: https://localhost  (or http://localhost:3000)
echo.
pause
