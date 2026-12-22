#!/usr/bin/env bash
# Linux version of check_db.bat: checks the database matches the backend code (migration
# version, every table and column the app uses, whether seed data is there yet).
# Read-only. Run it after the first start, before ./seed.sh. Works even when the backend
# keeps restarting: it uses a one-off backend container (tools/check_db.py).
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Checking the Access Hub database"
echo "======================================================="

ensure_docker || exit 1

docker compose run --rm --no-deps -T --entrypoint python backend - < tools/check_db.py
status=$?

echo
if [ $status -eq 0 ]; then
    echo "Database is complete."
elif [ $status -eq 1 ]; then
    echo "[ERROR] The database is not complete. See why the backend stopped with:"
    echo "        docker compose logs --tail 80 backend"
else
    echo "[ERROR] Could not check the database. Is accesshub-db running? (docker compose ps)"
fi
exit $status
