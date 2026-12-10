#!/usr/bin/env bash
# Linux version of rebuild.bat: rebuilds the application and pipeline images, then restarts.
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Rebuilding Access Hub application and pipeline images"
echo "======================================================="

ensure_docker || exit 1
check_env || exit 1
set_compose_files

SERVICES=(backend frontend qdrant_api camera_manager object_detector face_recognizer)
echo
echo "Building ${SERVICES[*]} ..."
if ! docker compose "${COMPOSE_FILES[@]}" build "${SERVICES[@]}"; then
    echo
    echo "[ERROR] Build failed. Please check the logs above."
    exit 1
fi

echo
echo "Restarting the stack with the new images..."
docker compose "${COMPOSE_FILES[@]}" up -d --remove-orphans

echo
docker compose "${COMPOSE_FILES[@]}" ps
echo
echo "Rebuild complete!"
echo "Web app: https://localhost  (or http://localhost:3000)"
