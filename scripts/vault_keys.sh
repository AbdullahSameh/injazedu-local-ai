#!/usr/bin/env bash
# The keys that open the channels' secrets (PF-M4b, specs/022 contracts/vault.md K, R):
#
#   prepare            create the two folders. Before the deploy; needs neither the image nor 0021
#   create             a key for each reader that has none. Running it again changes nothing
#   status             per reader: its key, its file, and how many values its service can open
#   rotate <reader>    a new key; every value is encrypted again for it. Deliveries go on
#   new <reader>       after a lost key: a new one. The values of that reader must be entered again
#
# The readers are `ingress` and `worker`. Called through `make vault-keys` in development and
# scripts/prod/vault-keys.sh on the server. DC is the docker compose command, VAULT_ROOT the folder.
# Prints no key. Never copy these folders next to a backup of the database.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DC:?set DC}" "${VAULT_ROOT:?set VAULT_ROOT}"

# The services run as this user's number. A file of root would be closed to them.
[ "$(id -u)" -ne 0 ] || { echo "vault-keys: run it without sudo" >&2; exit 1; }

if [ "${1:-}" = prepare ]; then
  for folder in "$(dirname "$VAULT_ROOT")" "$VAULT_ROOT" "$VAULT_ROOT/ingress" "$VAULT_ROOT/worker"; do
    [ -d "$folder" ] || { mkdir -m 700 "$folder"; echo "  created ${folder}"; }
  done
  chmod 700 "$VAULT_ROOT" "$VAULT_ROOT/ingress" "$VAULT_ROOT/worker"
  echo "  the folders are ready: ${VAULT_ROOT}"
  exit 0
fi

[ -d "$VAULT_ROOT/ingress" ] && [ -d "$VAULT_ROOT/worker" ] \
  || { echo "vault-keys: no folders in ${VAULT_ROOT}; run prepare first" >&2; exit 1; }
# Mounted for this one run: no service sees both folders.
exec $DC --profile tools run --rm -T --user "$(id -u):$(id -g)" -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$(cd "$VAULT_ROOT" && pwd):/vault" migrate python -m app.scripts.vault_keys "$@"
