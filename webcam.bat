@echo off
REM Streams this PC's webcam into Docker via the mediamtx relay.
REM Docker Desktop cannot access USB cameras, so ffmpeg captures it here and
REM publishes rtsp://127.0.0.1:8554/webcam. To use it, register a camera in the web app
REM with source URL rtsp://mediamtx:8554/webcam; camera_manager then reads it.
REM (127.0.0.1, not localhost: localhost resolves to ::1 first and hangs.)
cd /d "%~dp0"

REM Only one publisher per path: a second copy makes mediamtx drop the first,
REM and the two ffmpeg loops then knock each other off ("Broken pipe").
set "WEBCAM_TITLE=AccessHub Webcam Stream"
tasklist /v /fi "imagename eq cmd.exe" /fi "windowtitle eq %WEBCAM_TITLE%*" 2>nul | find /i "%WEBCAM_TITLE%" >nul
if %ERRORLEVEL% EQU 0 (
    echo [INFO] The webcam is already streaming in another window.
    echo        Close that window first if you want to restart it.
    pause
    exit /b 0
)
title %WEBCAM_TITLE%

set "WEBCAM_DEVICE="
set "MEDIAMTX_HOST_PORT="
for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
    if "%%a"=="WEBCAM_DEVICE" set "WEBCAM_DEVICE=%%b"
    if "%%a"=="MEDIAMTX_HOST_PORT" set "MEDIAMTX_HOST_PORT=%%b"
)
if not defined WEBCAM_DEVICE set "WEBCAM_DEVICE=Integrated Camera"
if not defined MEDIAMTX_HOST_PORT set "MEDIAMTX_HOST_PORT=8554"

where ffmpeg >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] ffmpeg not found in PATH.
    pause
    exit /b 1
)

echo Streaming webcam "%WEBCAM_DEVICE%" to rtsp://localhost:%MEDIAMTX_HOST_PORT%/webcam
echo Close this window to stop the webcam.

:loop
ffmpeg -hide_banner -loglevel warning ^
    -f dshow -rtbufsize 100M -framerate 30 -video_size 1280x720 -i video="%WEBCAM_DEVICE%" ^
    -c:v libx264 -preset ultrafast -tune zerolatency -profile:v baseline -pix_fmt yuv420p -g 30 ^
    -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:%MEDIAMTX_HOST_PORT%/webcam
echo ffmpeg exited, restarting in 3 seconds...
timeout /t 3 /nobreak >nul
goto loop
