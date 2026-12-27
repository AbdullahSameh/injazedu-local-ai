#!/usr/bin/env bash
# The drill of the public webhook address: about 19 minutes, in a quiet hour, before any real secret
# is set (PF-M4a; specs/021-pf-m4a-public-ingress/contracts/ingress.md T and G, quickstart.md §2).
#
#   scripts/prod/ingress-drill.sh [--minutes N] [--url URL]
#
# It gives the webhook service a database and two random secrets of its own, sends synthetic signed
# deliveries to the public address, and stops the service for three minutes. A guard watches the
# processor, the memory, the disk and the running services, and ends the drill at a limit.
#
# Whatever happens, also Ctrl-C and a closed terminal, the ending starts the service with its normal
# settings again and removes the database and the secrets. Exit status: 0 every line says pass, 1 one
# does not, 2 not started, 3 stopped by the guard, 4 the ending needs a person.
#
# In development: DC="docker compose --env-file .env -f infra/docker-compose.yml", --url
# http://ai-ingress:8080, and --stricter SIGNAL=LIMIT [--from-part N] to see the guard work.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."

DC="${DC:-scripts/prod/dc}"
database=injaz_ai_drill_test container=injazedu-ingress-drill
public=hooks.injazedu.co
arguments=("$@") known=()

env_value() { grep "^$1=" .env | head -n 1 | cut -d= -f2- || true; }
psql() { $DC exec -T postgres psql -qAt -v ON_ERROR_STOP=1 -U "$(env_value POSTGRES_USER)" "$@"; }
port="$(env_value INGRESS_HOST_PORT)"
service_says() { curl -sf --max-time 6 "http://127.0.0.1:${port:-18090}/health" || true; }
wait_for() { # a text in the service's report
  for _ in $(seq 1 60); do
    [[ "$(service_says)" == *"$1"* ]] && return 0
    sleep 1
  done
  return 1
}
refuse() { echo "ingress-drill: $1. Nothing was changed" >&2; exit 2; }

# T1: only while the address is not in use.
unset INGRESS_DATABASE_URL INGRESS_SECRETS_DIR
real_url="$(env_value INGRESS_DATABASE_URL)"
[ -n "$real_url" ] || refuse "no INGRESS_DATABASE_URL in .env"
real_database="$(env_value POSTGRES_DB)"
rows="$(psql -d "$real_database" -c 'SELECT (SELECT count(*) FROM inbound_events) + (SELECT count(*) FROM channel_accounts)')"
[ "$rows" = 0 ] || refuse "there are deliveries or channel accounts: the address is in use"
if grep -q '^DEPLOYMENT_ENV=production' .env; then secrets="$(dirname "$PWD")/secrets"; else secrets=.secrets; fi
[ -d "$secrets" ] || refuse "no folder ${secrets}"
[ -z "$(find "$secrets" -type f)" ] || refuse "a secret of a channel is set: the address is in use"
[[ "$(service_says)" == *'"can_store":true,"channels_open":0'* ]] || refuse "the webhook service is not ready, or a channel is open"
[ -z "$(docker ps -aq --filter "name=^${container}\$")" ] || refuse "a drill is already running"
if [[ " $* " != *" --url "* ]]; then
  # Looked up once. The drill opens a new connection for every call, and the server's name service now
  # and then needs 5 seconds, which would count as a slow answer of ours (research F89).
  address="$(getent ahostsv4 "$public" | awk 'NR == 1 { print $1 }')" || true
  [ -n "$address" ] || refuse "the address of ${public} was not found"
  arguments+=(--url "https://${public}") known=(--add-host "${public}:${address}")
fi

work="$(mktemp -d)"
ended="" job=""
ending() {
  status=$?
  [ -z "$ended" ] || return
  ended=1
  # From here on nothing may stop it: no second Ctrl-C, no closed terminal, no failed line.
  trap '' INT HUP TERM PIPE
  set +e
  if ! env echo "== ending: the normal settings again" 2>/dev/null; then
    # The terminal is gone. Bash keeps a text it could not write, and puts it into the next $( ).
    exec >/dev/null 2>&1
    echo
  fi
  docker rm -f "$container" >/dev/null 2>&1
  [ -z "$job" ] || wait "$job" 2>/dev/null  # It may be stopping or starting the service right now.
  unset INGRESS_DATABASE_URL INGRESS_SECRETS_DIR
  $DC up -d --no-deps ai-ingress >/dev/null 2>&1
  psql -d "$real_database" -c "DROP DATABASE IF EXISTS ${database} WITH (FORCE)" >/dev/null 2>&1
  rm -rf "${work:?}"
  local left=""
  wait_for '"can_store":true,"channels_open":0' || left+=" the service is not ready or still open;"
  local settings
  settings="$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}{{range .Mounts}}{{println .Source}}{{end}}' "$($DC ps -q ai-ingress)" 2>/dev/null)"
  [[ "$settings" == *"DATABASE_URL=${real_url}"$'\n'* ]] || left+=" the service has not its own database;"
  [[ "$settings" != *"$work"* ]] || left+=" the service has the drill's secrets;"
  [ "$(psql -d "$real_database" -c "SELECT count(*) FROM pg_database WHERE datname = '${database}'" 2>/dev/null)" = 0 ] || left+=" the database ${database} is still there;"
  [ ! -e "$work" ] || left+=" the folder ${work} is still there;"
  if [ -n "$left" ]; then
    echo "ATTENTION:${left} run: ${DC} up -d ai-ingress, and look again" >&2
    exit 4
  fi
  echo "  the service has its normal settings, no channel is open, and nothing is left"
  exit "$status"
}
trap ending EXIT
trap 'exit 130' INT
trap 'exit 129' HUP
trap 'exit 143' TERM

echo "== a database and secrets for the drill only"
psql -d "$real_database" -c "DROP DATABASE IF EXISTS ${database} WITH (FORCE)" -c "CREATE DATABASE ${database}" 2>/dev/null
# The empty table with its rules and its rights.
$DC exec -T postgres pg_dump -U "$(env_value POSTGRES_USER)" -d "$real_database" --schema-only --table=inbound_events \
  | psql -d "$database" >/dev/null
mkdir -p "$work/secrets/whatsapp_cloud"
random() { python3 -I -c 'import secrets; print(secrets.token_hex(24), end="")'; }
random > "$work/secrets/whatsapp_cloud/app_secret"
random > "$work/secrets/whatsapp_cloud/verify_token"
token="$(cat "$work/secrets/whatsapp_cloud/verify_token")"

export INGRESS_DATABASE_URL="${real_url%/*}/${database}" INGRESS_SECRETS_DIR="$work/secrets"
$DC up -d --no-deps ai-ingress >/dev/null 2>&1
wait_for '"can_store":true,"channels_open":1' || { echo "ingress-drill: the service did not start" >&2; exit 1; }
service="$($DC ps -q --no-trunc ai-ingress)"
model="$($DC ps -q --no-trunc ollama 2>/dev/null || true)"
network="$(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}' "$service")"

drill() {
  docker run --rm --init --name "$container" --network "$network" --cpus 1 --memory 256m \
    --read-only --cap-drop ALL --cap-add DAC_READ_SEARCH --security-opt no-new-privileges:true \
    -v /sys/fs/cgroup:/host/cgroup:ro -v "$work/secrets:/run/secrets/ingress:ro" \
    -e "INGRESS_ID=$service" -e "MODEL_ID=$model" ${known[@]+"${known[@]}"} \
    "$(docker inspect -f '{{.Image}}' "$service")" python -m app.scripts.ingress_drill "${arguments[@]}" \
    | while IFS= read -r line; do
        case "$line" in
          @stop) echo "  the service is stopped"; $DC stop ai-ingress >/dev/null 2>&1 ;;
          @start) $DC start ai-ingress >/dev/null 2>&1; echo "  the service is started" ;;
          "@stored "*) echo "${line#@stored }" > "$work/stored" ;;
          *) printf '%s\n' "$line" ;;
        esac
      done
}
# In the background, so that a signal is not held back until the drill is over.
drill &
job=$! status=0
wait "$job" || status=$?
[ -f "$work/stored" ] || exit "$status"

echo "== the database"
stored="$(cat "$work/stored")"
rows="$(psql -d "$database" -c 'SELECT count(*) FROM inbound_events')"
if [ "$rows" = "$stored" ]; then
  echo "  pass  every delivery that got 200 is stored once: ${rows} rows for ${stored} deliveries"
else
  # More rows than answers: a delivery was stored and its 200 got lost. The provider sends it again.
  echo "  FAIL  rows and answers differ: ${rows} rows for ${stored} deliveries"
  status=1
fi
restarts="$(docker inspect -f '{{.RestartCount}} {{.State.OOMKilled}}' "$service")"
if [ "$restarts" = "0 false" ]; then
  echo "  pass  the service never ended by itself"
else
  echo "  FAIL  the service ended by itself (restarts, out of memory: ${restarts})"
  status=1
fi
echo "Look for this planted token in nginx's logs (quickstart.md §2, step 6): ${token}"
[ "$status" -eq 0 ] && echo "PASSED" || echo "FAILED"
exit "$status"
