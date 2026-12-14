#!/usr/bin/env bash
# Linux version of seed.bat: seeds roles, orgs, users and cameras.
# Run once after the first start.sh (the backend creates the schema itself).
# Login passwords: SEED_SUPERADMIN_PASSWORD / SEED_USER_PASSWORD in .env,
# or the random ones printed below when those are empty.
source "$(dirname "$0")/tools/common.sh"

echo "======================================================="
echo "Seeding Access Hub database (roles, orgs, users, cameras)"
echo "======================================================="

if ! docker compose exec backend python manage.py seed-all; then
    echo
    echo "[ERROR] Seeding failed. Is the stack running? Try ./start.sh first."
    exit 1
fi

echo
echo "Seeding complete. Log in at https://localhost"
