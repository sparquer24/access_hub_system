#!/usr/bin/env bash
# Linux version of seed_crossing_geometry.bat: creates or updates only the cameras'
# crossing geometry (door lines, inside/outside areas, test walks), without the full seed.
# Run after ./seed.sh. Works with the stack running (inside the backend) or stopped
# (one-off backend container; only postgres is started).
#   ./seed_crossing_geometry.sh                     # organization "nikki"
#   ./seed_crossing_geometry.sh --org Nettlinx      # another organization
#   ./seed_crossing_geometry.sh --org Nettlinx --in-camera "Gate In" --out-camera "Gate Out"
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Seeding Access Hub crossing geometry (lines, zones, walks)"
echo "======================================================="

ensure_docker || exit 1
set_compose_files

if docker compose "${COMPOSE_FILES[@]}" ps --status running --services 2>/dev/null | grep -qx backend; then
    docker compose "${COMPOSE_FILES[@]}" exec backend python manage.py seed-crossing-geometry "$@"
    status=$?
else
    echo "The backend is not running; seeding from a one-off backend container."
    check_ports accesshub-db || exit 1
    if ! docker compose "${COMPOSE_FILES[@]}" up -d --wait accesshub-db; then
        echo
        echo "[ERROR] accesshub-db did not start. See: docker compose logs --tail 50 accesshub-db"
        exit 1
    fi
    # Background jobs off: this container only seeds.
    docker compose "${COMPOSE_FILES[@]}" run --rm --no-deps \
        -e CAMERA_HEALTH_SWEEP_SECONDS=0 -e EVENT_PAYMENT_SYNC_SECONDS=0 \
        --entrypoint python backend manage.py seed-crossing-geometry "$@"
    status=$?
fi

if [ $status -ne 0 ]; then
    echo
    echo "[ERROR] Crossing geometry seeding failed (error above). If it says a table does not"
    echo "        exist, run ./migrate.sh first; if no cameras were found, run ./seed.sh first."
    exit 1
fi

echo
echo "Crossing geometry seeding complete."
