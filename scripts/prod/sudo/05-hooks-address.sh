#!/usr/bin/env bash
# The webhook addresses get a key (PF-M4b; specs/022-pf-m4b-channels-and-secrets/contracts/
# webhook-addresses.md X8). Run once by the operator from the deployed checkout, after the deploy:
#
#   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/05-hooks-address.sh'
#
# It changes exactly this, and nothing else:
#   1. the one `location` line in /etc/nginx/sites-available/hooks.injazedu.co. The rest of that file is
#      certbot's too, so it is not replaced;
#   2. /etc/nginx/conf.d/injazedu-ai-hooks.conf, which is ours alone: copied from infra/nginx/.
# Both files are copied to a folder with the date first. If `nginx -t` fails, or the public address does
# not lead to the webhook service afterwards, both copies go back. Running it again changes nothing.
# The other sites' files are never read or written.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
cd "$(dirname "$0")/../../.."
etc="${NGINX_ETC:-/etc/nginx}" backups="${NGINX_BACKUPS:-/var/backups/injazedu-ai-nginx}"
host=hooks.injazedu.co
site="$etc/sites-available/$host" shared="$etc/conf.d/injazedu-ai-hooks.conf"
old='    location = /webhooks/whatsapp_cloud {'
new='    location ~ "^/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}$" {'

lines() { grep -cxF -- "$1" "$site" || true; }
leads_to_the_service() { # An invented key: the service answers 404 with nothing in it, nginx with a page.
  local key answer
  key="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
  answer="$(curl -s --max-time 10 --resolve "$host:443:127.0.0.1" -w '%{http_code}' \
    "https://$host/webhooks/whatsapp_cloud/$key" || true)"
  [ "$answer" = 404 ]
}

for file in "$site" "$shared"; do
  [ -f "$file" ] || { echo "05-hooks-address: there is no ${file}; run 02-nginx-certbot.sh first" >&2; exit 1; }
done
before="$(lines "$old")" after="$(lines "$new")"
case "$before $after" in
  "1 0" | "0 1") ;;
  *) echo "05-hooks-address: ${site} is not as expected (the old line ${before} times, the new one ${after} times). Nothing was changed" >&2; exit 1 ;;
esac

if [ "$after" = 1 ] && cmp -s infra/nginx/injazedu-ai-hooks.conf "$shared"; then
  echo "== both files are new already; nothing changed"
  leads_to_the_service || { echo "05-hooks-address: but the address does not lead to the webhook service. Is it running?" >&2; exit 1; }
  echo "  https://${host} leads to the webhook service"
  exit 0
fi

copy="$backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$copy"
chmod 700 "$backups" "$copy"
cp -p "$site" "$copy/site"
cp -p "$shared" "$copy/shared"
echo "== the files of before are in ${copy}"
put_back() {
  # Written into the same files, so that owner, mode and links stay.
  cat "$copy/site" > "$site"
  cat "$copy/shared" > "$shared"
}

echo "== the two files"
trap 'put_back; echo "05-hooks-address: stopped. Both files are as before" >&2' ERR INT TERM HUP
OLD="$old" NEW="$new" awk '$0 == ENVIRON["OLD"] { print ENVIRON["NEW"]; next } { print }' "$copy/site" > "$copy/changed"
cat "$copy/changed" > "$site"
cat infra/nginx/injazedu-ai-hooks.conf > "$shared"
trap - ERR INT TERM HUP

if ! nginx -t; then
  put_back
  echo "05-hooks-address: nginx -t failed. Both files are as before, and nothing was reloaded" >&2
  exit 1
fi
systemctl reload nginx
sleep 1
if ! leads_to_the_service; then
  put_back
  nginx -t && systemctl reload nginx
  echo "05-hooks-address: the address does not lead to the webhook service. Both files are as before, and nginx is reloaded" >&2
  exit 1
fi
echo "  https://${host} leads to the webhook service"
echo "To undo it: sudo sh -c 'cat ${copy}/site > ${site}; cat ${copy}/shared > ${shared}; nginx -t && systemctl reload nginx'"
