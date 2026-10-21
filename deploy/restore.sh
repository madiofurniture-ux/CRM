#!/usr/bin/env bash
# Restore a backup made by deploy/backup.sh.
#
#   ./deploy/restore.sh backups/db-YYYYmmdd-HHMMSS.tar.gz restore_check
#       loads the backup into a NEW database "restore_check" to test it
#       (nothing the app uses is touched)
#   ./deploy/restore.sh backups/db-YYYYmmdd-HHMMSS.tar.gz crm --replace
#       replaces the live database (DB_NAME, default "crm"): asks you to type
#       its name first. Take a fresh ./deploy/backup.sh before doing this.
#   ./deploy/restore.sh backups/uploads-YYYYmmdd-HHMMSS.tar.gz
#       puts back uploaded files (adds/overwrites, never deletes)
set -euo pipefail
cd "$(dirname "$0")/.."

FILE="${1:?Usage: deploy/restore.sh <backup file> [database] [--replace]}"
[ -f "$FILE" ] || { echo "No such file: $FILE"; exit 1; }

case "$(basename "$FILE")" in
  uploads-*)
    docker compose exec -T api tar -xzf - -C /app < "$FILE"
    echo "Uploaded files restored."
    exit 0 ;;
esac

TARGET="${2:?Name the database to restore into (a new name to test, or the live one with --replace)}"
ARGS=(--into-db "$TARGET")
if [ "${3:-}" = "--replace" ]; then
  LIVE="$(grep -E '^DB_NAME=' .env | cut -d= -f2-)"; LIVE="${LIVE:-crm}"
  if [ "$TARGET" = "$LIVE" ]; then
    read -r -p "This REPLACES the live database \"$LIVE\". Type its name to go on: " ans
    [ "$ans" = "$LIVE" ] || { echo "Stopped."; exit 1; }
    ARGS+=(--replace --confirm-db "$LIVE")
  else
    ARGS+=(--replace)
  fi
fi

docker compose exec -T api sh -c 'cat > /tmp/crm-restore.tar.gz' < "$FILE"
docker compose exec -T api sh -c "python tools/db_backup.py verify /tmp/crm-restore.tar.gz \
  && python tools/db_backup.py restore /tmp/crm-restore.tar.gz $(printf '%q ' "${ARGS[@]}"); \
  rc=\$?; rm -f /tmp/crm-restore.tar.gz; exit \$rc"
echo "Restored into \"$TARGET\"."
