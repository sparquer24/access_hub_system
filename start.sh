#!/usr/bin/env bash
# Linux version of start.bat: starts the full stack (web app + AI pipeline).
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Starting Access Hub Full Stack (Web App + AI Pipeline)"
echo "======================================================="

ensure_docker || exit 1
check_env || exit 1
set_compose_files
check_ports || exit 1

if ! docker compose "${COMPOSE_FILES[@]}" up -d --remove-orphans; then
    echo
    echo "[ERROR] Startup failed. Please check the logs above."
    exit 1
fi

if [ "$(read_env USE_WEBCAM | tr '[:upper:]' '[:lower:]')" = "true" ]; then
    echo "Starting webcam stream in the background (log: $WEBCAM_LOG_FILE)..."
    nohup bash ./webcam.sh >"$WEBCAM_LOG_FILE" 2>&1 &
fi

echo
docker compose "${COMPOSE_FILES[@]}" ps
echo
echo "All services started successfully!"
plain=$(read_env PLAIN_HTTP_PORT); plain=${plain:-3000}
echo "Web app:        https://$(read_env SERVER_NAME)  (or http://localhost:${plain##*:} on this machine)"
[ -n "$(read_env API_SERVER_NAME)" ] && echo "API:            https://$(read_env API_SERVER_NAME)"
[ -n "$(read_env DOCS_SERVER_NAME)" ] && echo "Swagger:        https://$(read_env DOCS_SERVER_NAME)"
rabbit_ui=$(read_env RABBITMQ_UI_HOST_PORT)
echo "RabbitMQ admin: http://localhost:${rabbit_ui:-15672}  (RABBITMQ_USER / RABBITMQ_PASSWORD in .env)"
