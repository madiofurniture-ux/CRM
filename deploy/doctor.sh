#!/usr/bin/env bash
# Check a docker compose install: settings that must be right before going
# live, then that every container is healthy and the API answers.
#   ./deploy/doctor.sh
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0; warn=0
ok()   { echo "  ok    $*"; }
bad()  { echo "  FAIL  $*"; fail=$((fail + 1)); }
note() { echo "  warn  $*"; warn=$((warn + 1)); }
val()  { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2-; }

echo "Settings (.env)"
if [ ! -f .env ]; then bad ".env is missing — run ./deploy/install.sh"; else
  perms="$(stat -c %a .env 2>/dev/null || stat -f %Lp .env)"
  [ "$perms" = "600" ] && ok ".env is private (600)" || note ".env is readable by others ($perms): chmod 600 .env"
  [ "$(val JWT_SECRET | wc -c)" -gt 32 ] && ok "JWT_SECRET is set" || bad "JWT_SECRET is missing or short"
  case "$(val SEED_MODE)" in
    demo) bad "SEED_MODE=demo loads sample data — use clean for a real business" ;;
    clean) ok "SEED_MODE=clean" ;;
    *) note "SEED_MODE is not clean (creates MADIO's role logins)" ;;
  esac
  if [ -n "$(val DOMAIN)" ]; then
    [ "$(val COMPOSE_PROFILES)" = "https" ] && ok "HTTPS on $(val DOMAIN)" || bad "DOMAIN is set but COMPOSE_PROFILES is not https"
  else
    note "No DOMAIN: served over plain HTTP — fine on an office network, not on the internet"
  fi
  [ "$(val CORS_ORIGINS)" = "*" ] && [ -n "$(val DOMAIN)" ] && note "CORS_ORIGINS=* — set it to https://$(val DOMAIN) unless another site calls the API"
fi

echo "Containers"
for svc in mongo api web; do
  state="$(docker compose ps --format '{{.Service}} {{.Health}} {{.State}}' 2>/dev/null | awk -v s="$svc" '$1==s {print $2" "$3}')"
  case "$state" in
    "healthy running"|" running") ok "$svc $state" ;;
    "starting running") note "$svc is still starting — run this again in a minute" ;;
    "") bad "$svc is not running" ;;
    *) bad "$svc $state" ;;
  esac
done

echo "App"
PORT="$(val HTTP_PORT)"; PORT="${PORT:-8080}"
if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then ok "API answers on port ${PORT}"; else bad "API does not answer on port ${PORT}"; fi
if [ -n "$(val DOMAIN)" ]; then
  if curl -fsS "https://$(val DOMAIN)/api/health" >/dev/null 2>&1; then ok "https://$(val DOMAIN) answers"; else note "https://$(val DOMAIN) does not answer yet (DNS or certificate)"; fi
fi

echo "Backups"
latest="$(ls -1t backups/db-*.tar.gz 2>/dev/null | head -1)"
if [ -z "$latest" ]; then note "No backup yet: ./deploy/backup.sh, then schedule it (docs/DEPLOY.md)"
elif [ -n "$(find "$latest" -mtime +2 2>/dev/null)" ]; then note "Newest backup is more than 2 days old: $latest"
else ok "Newest backup: $latest"; fi

echo
echo "$fail problem(s), $warn warning(s)."
[ "$fail" -eq 0 ]
