#!/usr/bin/env bash
# Linux version of webcam.bat: streams this machine's webcam into Docker via the mediamtx
# relay at rtsp://127.0.0.1:8554/webcam. Register a camera in the web app with source URL
# rtsp://mediamtx:8554/webcam; camera_manager then reads it.
# WEBCAM_DEVICE in .env picks the device (/dev/video0 when empty or not a /dev path).
# Ctrl+C (or ./stop.sh) stops it.
source "$(dirname "$0")/tools/common.sh"

# Only one publisher per path: a second copy makes mediamtx drop the first.
if [ -f "$WEBCAM_PID_FILE" ] && kill -0 "$(cat "$WEBCAM_PID_FILE")" 2>/dev/null; then
    echo "[INFO] The webcam is already streaming (PID $(cat "$WEBCAM_PID_FILE"))."
    echo "       Run ./stop.sh or kill that process first if you want to restart it."
    exit 0
fi

device=$(read_env WEBCAM_DEVICE)
case "$device" in
    /dev/*) ;;
    *) device=/dev/video0 ;;
esac

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "[ERROR] ffmpeg not found. Install it with: sudo apt install ffmpeg"
    exit 1
fi
if [ ! -e "$device" ]; then
    echo "[ERROR] Webcam $device not found. List cameras with: ls /dev/video*"
    exit 1
fi
if [ ! -r "$device" ]; then
    echo "[ERROR] No permission to read $device. Fix it once with:"
    echo "        sudo usermod -aG video \$USER   then log out and back in."
    exit 1
fi

echo $$ >"$WEBCAM_PID_FILE"
trap 'rm -f "$WEBCAM_PID_FILE"; exit 0' INT TERM

mediamtx_port=$(read_env MEDIAMTX_HOST_PORT)
mediamtx_port=${mediamtx_port:-8554}

echo "Streaming webcam $device to rtsp://localhost:${mediamtx_port}/webcam"
echo "Press Ctrl+C to stop the webcam."

while true; do
    ffmpeg -hide_banner -loglevel warning \
        -f v4l2 -framerate 30 -video_size 1280x720 -i "$device" \
        -c:v libx264 -preset ultrafast -tune zerolatency -profile:v baseline -pix_fmt yuv420p -g 30 \
        -f rtsp -rtsp_transport tcp "rtsp://127.0.0.1:${mediamtx_port}/webcam"
    echo "ffmpeg exited, restarting in 3 seconds..."
    sleep 3
done
