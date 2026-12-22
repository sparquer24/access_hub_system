#!/usr/bin/env bash
# Linux version of migrate.bat: creates or updates every database table (flask db upgrade)
# without starting the app, then checks the result (tools/check_db.py).
# Safe to run again: migrations that already ran are skipped. All migrations run in one
# transaction, so if one fails the database is left exactly as it was.
# New server: ./migrate.sh, then ./start.sh, then ./seed.sh
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Creating / updating the Access Hub database tables"
echo "======================================================="

ensure_docker || exit 1
set_compose_files
check_ports accesshub-db || exit 1

echo
echo "[1/4] Building the backend image (it carries the migrations)..."
if ! docker compose "${COMPOSE_FILES[@]}" build backend; then
    echo
    echo "[ERROR] Backend build failed. Please check the logs above."
    exit 1
fi

echo
echo "[2/4] Starting accesshub-db..."
if ! docker compose "${COMPOSE_FILES[@]}" up -d --wait accesshub-db; then
    echo
    echo "[ERROR] accesshub-db did not start. See: docker compose logs --tail 50 accesshub-db"
    exit 1
fi

echo
echo "[3/4] Running the migrations..."
# One-off backend container; its background jobs are switched off so it only migrates.
if ! docker compose "${COMPOSE_FILES[@]}" run --rm --no-deps \
        -e CAMERA_HEALTH_SWEEP_SECONDS=0 -e EVENT_PAYMENT_SYNC_SECONDS=0 \
        --entrypoint flask backend db upgrade; then
    echo
    echo "[ERROR] A migration failed (error above). The database was not changed."
    exit 1
fi

echo
echo "[4/4] Checking the tables..."
docker compose "${COMPOSE_FILES[@]}" run --rm --no-deps -T --entrypoint python backend - < tools/check_db.py
status=$?

echo
if [ $status -eq 0 ]; then
    echo "All tables are in place. Next: ./start.sh, then ./seed.sh (first install only)."
else
    echo "[ERROR] The migrations ran but the check found problems (listed above)."
fi
exit $status
