#!/usr/bin/env bash
# Linux version of stop.bat: stops the stack and the webcam stream.
source "$(dirname "$0")/tools/common.sh"

echo "Stopping Access Hub Full Stack..."

if [ -f "$WEBCAM_PID_FILE" ]; then
    pid=$(cat "$WEBCAM_PID_FILE")
    if kill -0 "$pid" 2>/dev/null; then
        echo "Stopping webcam stream..."
        kill "$pid" 2>/dev/null
        pkill -P "$pid" 2>/dev/null
    fi
    rm -f "$WEBCAM_PID_FILE"
fi

if ! docker info >/dev/null 2>&1; then
    echo "Docker is not running, so no Access Hub containers are running either."
    exit 0
fi

if ! docker compose down; then
    echo
    echo "[ERROR] Stopping failed. Please check the logs above."
    exit 1
fi
echo "All services stopped cleanly."
