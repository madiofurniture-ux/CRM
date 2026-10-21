#!/usr/bin/env bash
# Back up a docker compose install: the database (tools/db_backup.py — every
# collection, checksummed) and the uploaded files, into ./backups, keeping the
# newest $KEEP (default 14) of each.
#
#   ./deploy/backup.sh
#   crontab: 30 2 * * * cd /opt/crm && ./deploy/backup.sh >> backups/backup.log 2>&1
#
# The files hold every customer record: keep ./backups off the web, copy it to
# another machine or cloud drive, and test a restore now and then
# (docs/BACKUP_RESTORE.md). Restore the database with:
#   docker compose exec -T api python tools/db_backup.py restore /tmp/x.tar.gz --into-db <name> ...
set -euo pipefail
cd "$(dirname "$0")/.."

KEEP="${KEEP:-14}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
mkdir -p backups
chmod 700 backups

docker compose ps --status running api | grep -q api || { echo "The api container is not running."; exit 1; }

DB_FILE="backups/db-${STAMP}.tar.gz"
docker compose exec -T api sh -c "python tools/db_backup.py backup /tmp/crm-backup.tar.gz >/dev/null \
  && python tools/db_backup.py verify /tmp/crm-backup.tar.gz >/dev/null \
  && cat /tmp/crm-backup.tar.gz && rm -f /tmp/crm-backup.tar.gz" > "$DB_FILE"
[ -s "$DB_FILE" ] || { echo "Database backup is empty"; rm -f "$DB_FILE"; exit 1; }

UP_FILE="backups/uploads-${STAMP}.tar.gz"
docker compose exec -T api tar -czf - -C /app uploads > "$UP_FILE"

chmod 600 "$DB_FILE" "$UP_FILE"
for kind in db uploads; do
  ls -1t backups/${kind}-*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f
done
echo "$(date -u +%FT%TZ) backed up: $DB_FILE ($(du -h "$DB_FILE" | cut -f1)), $UP_FILE ($(du -h "$UP_FILE" | cut -f1))"
