#!/usr/bin/env bash
# Linux version of seed.bat: seeds roles, orgs, users and cameras.
# Run once on a new install, after ./migrate.sh (or ./start.sh). Works with the stack running
# (inside the backend) or stopped (one-off backend container; only postgres is started).
# Login passwords: SEED_SUPERADMIN_PASSWORD / SEED_USER_PASSWORD in .env,
# or the random ones printed below when those are empty.
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Seeding Access Hub database (roles, orgs, users, cameras)"
echo "======================================================="

ensure_docker || exit 1
set_compose_files

if docker compose "${COMPOSE_FILES[@]}" ps --status running --services 2>/dev/null | grep -qx backend; then
    docker compose "${COMPOSE_FILES[@]}" exec backend python manage.py seed-all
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
        --entrypoint python backend manage.py seed-all
    status=$?
fi

if [ $status -ne 0 ]; then
    echo
    echo "[ERROR] Seeding failed (error above). If it says a table does not exist, run"
    echo "        ./migrate.sh first."
    exit 1
fi

server=$(read_env SERVER_NAME)
echo
echo "Seeding complete. Log in at https://${server:-localhost}"
