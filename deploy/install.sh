#!/usr/bin/env bash
# One-command install of the CRM on a Linux server or laptop with Docker.
#
#   ./deploy/install.sh "Sunrise Interiors"          # company name
#   HTTP_PORT=80 ./deploy/install.sh "Sunrise Interiors"
#   DOMAIN=crm.sunrise.in ./deploy/install.sh "Sunrise Interiors"
#                                                     # public HTTPS (DNS must point here)
#
# Writes .env (random JWT secret, random 6-digit admin PIN, your company),
# builds and starts MongoDB + API + web with docker compose, waits until the
# app answers, and prints the address and the first login. Safe to re-run:
# an existing .env is kept, so secrets and data are never replaced.
set -euo pipefail

cd "$(dirname "$0")/.."

command -v docker >/dev/null || { echo "Docker is not installed: https://docs.docker.com/engine/install/"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is required (docker compose …)."; exit 1; }

COMPANY="${1:-${COMPANY:-My Company}}"
PORT="${HTTP_PORT:-8080}"
DOMAIN="${DOMAIN:-}"
if [ -n "$DOMAIN" ]; then
  case "$DOMAIN" in
    *[!A-Za-z0-9.-]*|.*|*.) echo "DOMAIN must be a plain host name like crm.example.com"; exit 1 ;;
  esac
  PROFILES=https
else
  PROFILES=
fi

rand() { python3 -c "import secrets,sys; print(secrets.token_urlsafe(int(sys.argv[1])))" "$1" 2>/dev/null \
         || head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
pin() { python3 -c "import secrets; print(secrets.randbelow(900000) + 100000)" 2>/dev/null \
        || echo $(( (RANDOM * 32768 + RANDOM) % 900000 + 100000 )); }

if [ -f .env ]; then
  echo "Keeping the existing .env (delete it to start over — that does NOT delete data)."
  NEW_PIN=""
else
  SLUG="$(printf '%s' "$COMPANY" | tr '[:upper:]' '[:lower:]' | tr -cs 'a-z0-9' '-' | sed 's/^-*//; s/-*$//' | cut -c1-40)"
  SLUG="${SLUG:-mycompany}"
  NEW_PIN="$(pin)"
  sed -e "s|^DEFAULT_TENANT=.*|DEFAULT_TENANT=${SLUG}|" \
      -e "s|^DEFAULT_TENANT_NAME=.*|DEFAULT_TENANT_NAME=${COMPANY}|" \
      -e "s|^OWNER_ADMIN_PIN=.*|OWNER_ADMIN_PIN=${NEW_PIN}|" \
      -e "s|^JWT_SECRET=.*|JWT_SECRET=$(rand 48)|" \
      -e "s|^HTTP_PORT=.*|HTTP_PORT=${PORT}|" \
      -e "s|^PRODUCT_NAME=.*|PRODUCT_NAME=${COMPANY} CRM|" \
      -e "s|^LOGO_LETTER=.*|LOGO_LETTER=$(printf '%s' "$COMPANY" | cut -c1 | tr '[:lower:]' '[:upper:]')|" \
      -e "s|^DOMAIN=.*|DOMAIN=${DOMAIN}|" \
      -e "s|^COMPOSE_PROFILES=.*|COMPOSE_PROFILES=${PROFILES}|" \
      .env.example > .env
  chmod 600 .env
  echo "Wrote .env for \"${COMPANY}\" (company id: ${SLUG})."
fi

echo "Building and starting (first run takes a few minutes)…"
docker compose up -d --build

echo -n "Waiting for the app"
for _ in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    echo " — ready."
    echo
    DOMAIN_SET="$(grep -E '^DOMAIN=' .env | cut -d= -f2-)"
    if [ -n "$DOMAIN_SET" ]; then
      echo "  Open:      https://${DOMAIN_SET}   (the certificate can take a minute on first start)"
    else
      echo "  Open:      http://localhost:${PORT}   (or http://<this-server's-IP>:${PORT})"
    fi
    if [ -n "${NEW_PIN}" ]; then
      echo "  Sign in:   \"Sign in with your username\" → admin, PIN ${NEW_PIN}"
      echo "             (also saved in .env as OWNER_ADMIN_PIN — change it after signing in)"
    fi
    echo "  Then:      Admin → Business Setup to pick your industry and add your GST details."
    echo "  Backups:   ./deploy/backup.sh (add it to cron — docs/DEPLOY.md)"
    echo "  Health:    ./deploy/doctor.sh"
    exit 0
  fi
  echo -n "."; sleep 2
done
echo
echo "The app did not answer in time. Check: docker compose ps && docker compose logs api"
exit 1
