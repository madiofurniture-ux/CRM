#!/usr/bin/env bash
# Upgrade a docker compose install to the latest code: back up first, pull,
# rebuild, restart, and wait until the app answers again. Data volumes and .env
# are kept.
#
#   ./deploy/update.sh            # latest of the current branch
#   BRANCH=main ./deploy/update.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "1/4 Backing up…"
./deploy/backup.sh

echo "2/4 Fetching the new version…"
if [ -n "${BRANCH:-}" ]; then git checkout "$BRANCH"; fi
git pull --ff-only

echo "3/4 Rebuilding and restarting…"
docker compose up -d --build --remove-orphans

echo "4/4 Checking…"
./deploy/doctor.sh
