#!/usr/bin/env bash
# Stores one secret of a channel on this server (PF-M4a, contracts/ingress.md S4):
#
#   scripts/prod/set-secret.sh whatsapp_cloud app_secret|verify_token|access_token
#
# Asks for the value without showing it, and writes it to a file that only this user can read, outside
# the checkout. Prints a short fingerprint and never the value. It counts at the next delivery; nothing
# needs a restart. A channel is open while both its app_secret and its verify_token exist, so removing
# one of the two files closes it at once.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."

usage="usage: scripts/prod/set-secret.sh whatsapp_cloud app_secret|verify_token|access_token"
channel="${1:-}" name="${2:-}"
[ "$#" -eq 2 ] && [ "$channel" = whatsapp_cloud ] || { echo "$usage" >&2; exit 2; }
case "$name" in
  app_secret | verify_token) reader=ingress ;;  # The public webhook service.
  access_token) reader=sender ;;                # The worker, from CM-M2 on.
  *) echo "$usage" >&2; exit 2 ;;
esac
# The services run as this user's number. A file of root would be closed to them.
[ "$(id -u)" -ne 0 ] || { echo "set-secret: run it without sudo" >&2; exit 1; }

if grep -qs '^DEPLOYMENT_ENV=production' .env; then root="$(dirname "$PWD")/secrets"; else root=.secrets; fi
root="${INGRESS_SECRETS_ROOT:-$root}"
[ -d "$root/$reader" ] || { echo "set-secret: no folder ${root}/${reader}; run the ingress-role script first" >&2; exit 1; }
folder="$root/$reader/$channel"

IFS= read -rsp "Value of ${channel} ${name} (not shown): " value || true
echo
value="${value//[$' \t\r\n']/}"
[ -n "$value" ] || { echo "set-secret: nothing entered; nothing changed" >&2; exit 1; }

mkdir -p "$folder"
new="$(mktemp "$folder/.new.XXXXXX")"
trap 'rm -f "$new"' EXIT
printf '%s' "$value" > "$new"
mv "$new" "$folder/$name"
# python3 and not sha256sum, which macOS does not have. The value goes in on standard input.
print_="import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:8])"
echo "stored ${channel} ${name} (${#value} characters, fingerprint $(printf '%s' "$value" | python3 -I -c "$print_"))"

if [ "$reader" = ingress ]; then
  if [ -s "$folder/app_secret" ] && [ -s "$folder/verify_token" ]; then
    echo "${channel} is OPEN: signed deliveries are accepted from now on"
  else
    echo "${channel} is still closed: it needs both app_secret and verify_token"
  fi
fi
