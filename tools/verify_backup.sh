#!/usr/bin/env bash
# Verify an Access Hub PostgreSQL .dump backup by checking its TOC (pg_restore -l)
# and performing a test restore into a temporary database (access_hub_verify), then
# cleaning up the temporary database.
#
# Usage:
#   bash tools/verify_backup.sh [path/to/backup.dump]
set -euo pipefail
source "$(dirname "$0")/common.sh"

ensure_docker || exit 1
set_compose_files

DUMP_FILE="${1:-}"
if [ -z "$DUMP_FILE" ]; then
    DUMP_FILE=$(ls -1t backups/*.dump 2>/dev/null | head -n 1 || true)
fi

if [ -z "$DUMP_FILE" ] || [ ! -f "$DUMP_FILE" ]; then
    echo "[ERROR] No .dump file found${1:+ at '$1'}."
    exit 1
fi

VERIFY_DB="access_hub_verify"
DB_USER=$(read_env POSTGRES_USER)
DB_USER="${DB_USER:-admin}"

echo "======================================================="
echo "Verifying Access Hub backup: $DUMP_FILE"
echo "======================================================="

if ! docker compose "${COMPOSE_FILES[@]}" ps --status running --services 2>/dev/null | grep -qx accesshub-db; then
    echo "[ERROR] accesshub-db is not running. Start it with: docker compose up -d --wait accesshub-db"
    exit 1
fi

cleanup() {
    docker compose "${COMPOSE_FILES[@]}" exec -T accesshub-db \
        sh -c "PGPASSWORD=\"\$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"$DB_USER\" -d postgres -c \"DROP DATABASE IF EXISTS \\\"$VERIFY_DB\\\" WITH (FORCE);\"" \
        >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[1/3] Checking archive TOC (pg_restore -l)..."
TOC_COUNT=$(docker compose "${COMPOSE_FILES[@]}" exec -T accesshub-db pg_restore -l < "$DUMP_FILE" | wc -l)
if [ "${TOC_COUNT:-0}" -le 0 ]; then
    echo "[ERROR] pg_restore -l returned no entries for $DUMP_FILE."
    exit 1
fi
echo "      TOC entries: $TOC_COUNT"

echo "[2/3] Creating temporary database $VERIFY_DB and restoring..."
cleanup
docker compose "${COMPOSE_FILES[@]}" exec -T accesshub-db \
    sh -c "PGPASSWORD=\"\$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"$DB_USER\" -d postgres -c \"CREATE DATABASE \\\"$VERIFY_DB\\\";\""
docker compose "${COMPOSE_FILES[@]}" exec -T accesshub-db \
    sh -c "PGPASSWORD=\"\$POSTGRES_PASSWORD\" pg_restore -U \"$DB_USER\" -d \"$VERIFY_DB\" --no-owner --no-privileges --exit-on-error" < "$DUMP_FILE"

echo "[3/3] Sanity-checking restored schema and counts..."
docker compose "${COMPOSE_FILES[@]}" exec -T accesshub-db \
    sh -c "PGPASSWORD=\"\$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"$DB_USER\" -d \"$VERIFY_DB\" -Atc \"
      SELECT 'alembic_version=' || COALESCE((SELECT string_agg(version_num, ',') FROM alembic_version), 'missing');
      SELECT 'public_tables=' || count(*) FROM information_schema.tables WHERE table_schema = 'public';
      SELECT 'roles=' || count(*) FROM roles;
      SELECT 'users=' || count(*) FROM users;
      SELECT 'organizations=' || count(*) FROM organizations;
    \""

echo
echo "[OK] Backup verified successfully via restore into $VERIFY_DB (cleaned up)."
