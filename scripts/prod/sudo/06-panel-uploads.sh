#!/usr/bin/env bash
# The control panel takes files of 100 MB at one address (CM-M2; specs/023-cm-m2-whatsapp-channel/research.md
# F156, D-CM-61). Run once by the operator from the deployed checkout, after the deploy:
#
#   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/06-panel-uploads.sh'
#
# It adds one `location` to /etc/nginx/sites-available/ai-control.injazedu.co, copied from infra/nginx/, and
# changes nothing else there: the rest of that file is certbot's too, so it is not replaced. Every other address
# of the panel still takes 2 MB. And /etc/nginx/conf.d/injazedu-ai-limits.conf, which is ours alone, becomes the
# repository's: it gets the two zones that the location names (few uploads at a time). Both files are copied to a
# folder with the date first. If `nginx -t` fails, or the two limits are not as they should be afterwards, the
# copies go back. Running it again changes nothing.
# The other sites' files are never read or written.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
cd "$(dirname "$0")/../../.."
etc="${NGINX_ETC:-/etc/nginx}" backups="${NGINX_BACKUPS:-/var/backups/injazedu-ai-nginx}"
host=ai-control.injazedu.co
site="$etc/sites-available/$host" source="infra/nginx/$host.conf"
zones="$etc/conf.d/injazedu-ai-limits.conf" our_zones="infra/nginx/injazedu-ai-limits.conf"
opens='    location ~ "^/livewire-[0-9a-f]{8}/upload-file$" {'
next='    location / {'
limit='    client_max_body_size 2m;'

lines() { grep -cxF -- "$1" "$site" || true; }
status_of() { # What the panel says to 3 MB at this address. Nobody is signed in, and the panel has no such upload.
  head -c 3000000 /dev/zero | curl -s -o /dev/null --max-time 20 --resolve "$host:443:127.0.0.1" -w '%{http_code}' \
    -H 'Expect:' --data-binary @- "https://$host$1" || true
}
limits_are_right() { # nginx lets it through at the one address, where the panel knows no such page, and at no other.
  [ "$(status_of /livewire-00000000/upload-file)" = 404 ] && [ "$(status_of /livewire-00000000/update)" = 413 ]
}

[ -f "$site" ] || { echo "06-panel-uploads: there is no ${site}; run 02-nginx-certbot.sh first" >&2; exit 1; }
# Only what the repository has too, so nothing that somebody added there is lost.
[ -f "$zones" ] && ! grep -vxFf "$our_zones" "$zones" | grep -q '^[^#]' \
  || { echo "06-panel-uploads: ${zones} is not as expected. Nothing was changed" >&2; exit 1; }
case "$(lines "$opens") $(lines "$next") $(lines "$limit") $(grep -c upload-file "$site" || true)" in
  "1 1 1 1")
    cmp -s "$our_zones" "$zones" || { echo "06-panel-uploads: ${zones} is not as expected. Nothing was changed" >&2; exit 1; }
    echo "== the location is there already; nothing changed"
    limits_are_right || { echo "06-panel-uploads: but the limits are not as they should be. Is the panel running?" >&2; exit 1; }
    echo "  https://${host} takes 100 MB at one address, and 2 MB at every other"
    exit 0
    ;;
  "0 1 1 0") ;;
  *) echo "06-panel-uploads: ${site} is not as expected. Nothing was changed" >&2; exit 1 ;;
esac

# The location with the comment above it, and the empty line after it.
added="$(OPENS="$opens" awk '
  /^    #/ && !found { above = above $0 "\n"; next }
  $0 == ENVIRON["OPENS"] { found = 1; printf "%s", above }
  found { print }
  found && $0 == "    }" { exit }
  { above = "" }' "$source")"
[ "$(tail -n 1 <<< "$added")" = "    }" ] || { echo "06-panel-uploads: ${source} has no such location. Nothing was changed" >&2; exit 1; }

copy="$backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$copy"
chmod 700 "$backups" "$copy"
cp -p "$site" "$copy/panel"
cp -p "$zones" "$copy/limits"
echo "== the files of before are in ${copy}"
put_back() { cat "$copy/panel" > "$site"; cat "$copy/limits" > "$zones"; } # Into the same files, so that owner, mode and links stay.

echo "== two zones and one location"
trap 'put_back; echo "06-panel-uploads: stopped. The files are as before" >&2' ERR INT TERM HUP
cat "$our_zones" > "$zones"
ADDED="$added" NEXT="$next" awk '$0 == ENVIRON["NEXT"] { print ENVIRON["ADDED"] "\n" } { print }' "$copy/panel" > "$copy/changed"
cat "$copy/changed" > "$site"
trap - ERR INT TERM HUP

if ! nginx -t; then
  put_back
  echo "06-panel-uploads: nginx -t failed. The files are as before, and nothing was reloaded" >&2
  exit 1
fi
systemctl reload nginx
sleep 1
if ! limits_are_right; then
  put_back
  nginx -t && systemctl reload nginx
  echo "06-panel-uploads: the limits are not as they should be. The files are as before, and nginx is reloaded" >&2
  exit 1
fi
echo "  https://${host} takes 100 MB at one address, and 2 MB at every other"
echo "To undo it: sudo sh -c 'cat ${copy}/panel > ${site}; cat ${copy}/limits > ${zones}; nginx -t && systemctl reload nginx'"
