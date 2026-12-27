#!/usr/bin/env bash
# Creates the login of the public webhook service on the running Postgres (PF-M4a, data-model §1).
#
#   scripts/ingress_role.sh <database>...      through `make ingress-role` or scripts/prod/ingress-role.sh
#
# Postgres is not restarted, and no container gets the password but ai-ingress itself. Adds what is
# missing to .env and creates the folders for the secrets. Prints no value. Safe to run again.
# DC is the docker compose command to use.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DC:?set DC}" "${1:?name at least one database}"

[ -f .env ] || { echo "ingress-role: no .env" >&2; exit 1; }
env_value() { grep "^$1=" .env | head -n 1 | cut -d= -f2- || true; }
add() {
  # A file that does not end with a new line would swallow the first one added.
  [ -z "$(tail -c 1 .env)" ] || echo >> .env
  printf '%s=%s\n' "$1" "$2" >> .env
  echo "  .env: added $1"
}

if [ -z "$(env_value AI_INGRESS_PASSWORD)" ]; then
  # Hex, like init-env.sh: safe inside a connection string and between SQL quotes.
  add AI_INGRESS_PASSWORD "$(python3 -I -c 'import secrets; print(secrets.token_hex(24))')"
fi
password="$(env_value AI_INGRESS_PASSWORD)"
if ! [[ "$password" =~ ^[0-9a-f]{32,}$ ]]; then
  echo "ingress-role: AI_INGRESS_PASSWORD in .env must be 32 or more hex digits" >&2
  exit 1
fi
if [ -z "$(env_value INGRESS_DATABASE_URL)" ]; then
  add INGRESS_DATABASE_URL "postgresql+psycopg://ai_ingress:${password}@postgres:5432/$(env_value POSTGRES_DB)"
fi
[ -n "$(env_value INGRESS_HOST_PORT)" ] || add INGRESS_HOST_PORT 18090

for database in "$@"; do
  # On standard input, so that the password is in no argument list.
  { printf '\\set ingress_password %s\n' "$password"; cat infra/postgres/ingress-role.sql; } \
    | $DC exec -T postgres psql -qAt -v ON_ERROR_STOP=1 -U "$(env_value POSTGRES_USER)" -d "$database"
done

secrets="${INGRESS_SECRETS_ROOT:-.secrets}"
for folder in "$secrets" "$secrets/ingress" "$secrets/sender"; do
  [ -d "$folder" ] || { mkdir -m 700 "$folder"; echo "  created ${folder}"; }
done
