#!/usr/bin/env bash
# The proof that no secret and no customer's words reach a log of the public webhook service, whatever
# fails (PF-M4a, EC-8; specs/021-pf-m4a-public-ingress/contracts/ingress.md Q; and since PF-M4b also no
# key, no sealed value and no key of an address: specs/022 contracts/webhook-addresses.md Q; and since
# CM-M2 an app over its limit: specs/023 contracts/receiving.md X1).
#
#   make check-ingress-logs            about two minutes; development only
#
# It starts the real image, a Postgres with the real migrations and nginx 1.24 with the real files, on a
# network of their own. Everything is removed afterwards. It plants words, causes every failure of Q1–Q5,
# Q7, Q8 and Q9, and searches all logs of all three. Then it switches off the two protections, and the same search
# must find the words: a search that cannot fail proves nothing. (Q6 is tests/communication/test_ingress_logs.py;
# the worker and the file service are tests/communication/test_no_text_in_logs.py.)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

n="pfm4a-logs-$$"
work="$(mktemp -d)"
cleanup() {
  docker rm -fv "$n-nginx" "$n-ingress" "$n-wrong" "$n-postgres" >/dev/null 2>&1 || true
  docker network rm "$n" >/dev/null 2>&1 || true
  rm -rf "${work:?}"
}
trap cleanup EXIT

secret() { python3 -I -c 'import secrets; print(secrets.token_hex(16))'; }
db_login_value="$(secret)$(secret)"
words="planted-words-$(secret)" wrong_password="planted-password-$(secret)"
body="{\"text\": \"$words\"}"
sign() { printf '%s' "$1" | openssl dgst -sha256 -hmac "$signs_with" | awk '{print $NF}'; }
failed=0

say() { printf '  %-58s %s\n' "$1" "$2"; }
expect() { # what, wanted status, got
  if [ "$2" = "$3" ]; then say "$1" "$3"; else say "$1" "$3, expected $2  <-- WRONG"; failed=1; fi
}

echo "== start"
image="$(docker build -q apps/ai-api)"
docker network create "$n" >/dev/null
docker run -d --name "$n-postgres" --network "$n" --network-alias postgres \
  -e POSTGRES_PASSWORD=x -e AI_MIGRATOR_PASSWORD=x -e AI_APP_PASSWORD=x -e AI_CONTROL_PASSWORD=x \
  -v "$PWD/infra/postgres/initdb/00-extensions.sql:/docker-entrypoint-initdb.d/00.sql:ro" \
  -v "$PWD/infra/postgres/initdb/01-roles.sql:/docker-entrypoint-initdb.d/01.sql:ro" \
  pgvector/pgvector:pg16 >/dev/null
psql() { docker exec -i "$n-postgres" psql -qAt -v ON_ERROR_STOP=1 -U postgres "$@"; }
# Over TCP: while the first start prepares the cluster, it listens on its socket only.
until docker exec "$n-postgres" pg_isready -qh 127.0.0.1; do sleep 0.5; done
{ printf '\\set ingress_password %s\n' "$db_login_value"; cat infra/postgres/ingress-role.sql; } | psql >/dev/null
docker run --rm --network "$n" -e DATABASE_URL=x -e REDIS_URL=x \
  -e MIGRATOR_DATABASE_URL=postgresql+psycopg://ai_migrator:x@postgres/postgres \
  "$image" alembic upgrade head >/dev/null 2>&1

# One address with a key and secrets of its own, made as the drill makes them. The first app secret
# becomes the former one, and a second takes its place: both must stay out of the logs.
mkdir "$work/drill"
chmod a+rX "$work"
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$work/drill:/drill" -e PYTHONDONTWRITEBYTECODE=1 \
  "$image" python -m app.scripts.ingress_drill_setup /drill | psql >/dev/null
former="$(cat "$work/drill/address/app_secret")" token="$(cat "$work/drill/address/verify_token")"
path="$(cat "$work/drill/address/path")" signs_with="planted-app-$(secret)"
key_file="$(ls "$work"/drill/vault/ingress/*.key)"
public="$(psql -c "SELECT encode(public_key, 'hex') FROM vault_keys")"
sealed="$(docker run --rm --network none "$image" python -c "
import sys
from nacl.public import PublicKey, SealedBox
print(SealedBox(PublicKey(bytes.fromhex(sys.argv[1]))).encrypt(sys.argv[2].encode()).hex())" "$public" "$signs_with")"
psql >/dev/null <<SQL
UPDATE vault_secrets SET valid_until = now() + interval '7 days' WHERE kind = 'app_secret';
INSERT INTO vault_secrets (kind, app_id, fingerprint) SELECT 'app_secret', id, '00000000' FROM meta_apps;
INSERT INTO vault_sealed (secret_id, key_id, sealed) SELECT s.id, k.id, '\x$sealed' FROM vault_secrets s, vault_keys k
WHERE s.kind = 'app_secret' AND s.valid_until IS NULL;
SQL
signature="$(sign "$body")"
planted=("$signs_with" "$former" "$token" "$db_login_value" "$words" "$wrong_password" "$signature" "${path##*/}" "$(cat "$key_file")")
while IFS= read -r value; do planted+=("$value"); done < <(psql -c "SELECT encode(sealed, 'hex') FROM vault_sealed")
[ "${#planted[@]}" -eq 12 ] || { echo "the planted values are not complete" >&2; exit 1; }

docker run -d --name "$n-ingress" --network "$n" --network-alias ingress --user "$(id -u):$(id -g)" --read-only \
  --cap-drop ALL --security-opt no-new-privileges:true --memory 192m \
  -v "$work/drill/vault/ingress:/run/secrets/vault:ro" \
  -e "DATABASE_URL=postgresql+psycopg://ai_ingress:$db_login_value@postgres/postgres" \
  "$image" python -m app.ingress_main >/dev/null

# The real nginx files. Changed: the address of the service, and the TLS listener that certbot adds.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=hooks.injazedu.co \
  -keyout "$work/key.pem" -out "$work/cert.pem" 2>/dev/null
chmod a+r "$work/key.pem"
mkdir "$work/conf.d"
cp infra/nginx/injazedu-ai-hooks.conf "$work/conf.d/"
site() { # an extra line for the location, and the error log to use
  sed -e 's|http://127.0.0.1:18090|http://ingress:8080|' \
    -e 's|listen \[::\]:80;|listen 443 ssl; ssl_certificate /work/cert.pem; ssl_certificate_key /work/key.pem;|' \
    -e "s|proxy_http_version 1.1;|proxy_http_version 1.1; $1|" -e "s|error_log /dev/null crit;|$2|" \
    infra/nginx/hooks.injazedu.co.conf > "$work/conf.d/site.conf"  # After the other file, as in production.
}
site "" "error_log /dev/null crit;"
docker run -d --name "$n-nginx" --network "$n" -p 127.0.0.1::80 -p 127.0.0.1::443 \
  -v "$work:/work:ro" -v "$work/conf.d:/etc/nginx/conf.d:ro" nginx:1.24-alpine >/dev/null
sleep 1
docker exec "$n-nginx" nginx -t 2>/dev/null || { docker logs "$n-nginx"; exit 1; }
reload() { # A changed file can take a moment to reach the container whole.
  until docker exec "$n-nginx" nginx -t 2>/dev/null; do sleep 0.5; done
  docker exec "$n-nginx" nginx -s reload 2>/dev/null
  sleep 1
}
http="$(docker port "$n-nginx" 80 | cut -d: -f2)" https="$(docker port "$n-nginx" 443 | cut -d: -f2)"
site_curl() {
  curl -sk --max-time 25 --resolve "hooks.injazedu.co:$https:127.0.0.1" \
    --resolve "hooks.injazedu.co:$http:127.0.0.1" "$@"
}
hook="https://hooks.injazedu.co:$https$path"
status() { site_curl -o /dev/null -w '%{http_code}' "$@" || true; }
post() { status -X POST -H "X-Hub-Signature-256: sha256=$signature" --data-binary "$body" "$@" "$hook"; }
query="hub.mode=subscribe&hub.challenge=$words&hub.verify_token"
shake() { status "$hook?$query=$token$1"; }
until [ "$(shake "")" = 200 ]; do sleep 0.5; done

echo "== Q1 the first call"
expect "the right token" 200 "$(shake "")"
expect "a wrong token" 403 "$(shake x)"
plain="http://hooks.injazedu.co:$http$path?$query=$token"
expect "over plain HTTP" "301 https://hooks.injazedu.co/" "$(site_curl -o /dev/null -w '%{http_code} %{redirect_url}' "$plain")"
expect "the token in another path" 404 "$(status "https://hooks.injazedu.co:$https/$token?x=$token")"
expect "the address without its key" 404 "$(status "https://hooks.injazedu.co:$https/webhooks/whatsapp_cloud?$query=$token")"
expect "an invented key" 404 "$(status "${hook%/*}/$(secret)?$query=$token")"
expect "a key that is too long" 404 "$(status "${hook}x?$query=$token")"
expect "a delivery" 200 "$(post)"
expect "one signed with the former secret" 200 "$(status -H "X-Hub-Signature-256: sha256=$(signs_with="$former" sign "$body ")" --data-binary "$body " "$hook")"
expect "a delivery with a wrong signature" 401 "$(status -H "X-Hub-Signature-256: sha256=$(sign x)" --data-binary "$body" "$hook")"

echo "== Q3 callers who misbehave"
head -c 5000000 /dev/zero > "$work/long"
expect "5 MB" 413 "$(status -H "X-Hub-Signature-256: sha256=$signature" --data-binary "@$work/long" "$hook")"
head -c 3000000 /dev/zero > "$work/long"
# 502 is right too: the service answers without reading the body, and nginx may still be sending it (022 webhook-addresses Q).
unsigned="$(status --data-binary "@$work/long" "$hook")"
expect "3 MB without a signature" 401 "${unsigned/502/401}"
python3 -I - "$http" "$https" "$token" "$words" "$signature" "$path" <<'PY'
import socket, ssl, sys
http, https, token, words, signature, path = sys.argv[1:]
context = ssl._create_unverified_context()
path = f"{path}?hub.verify_token={token}"
for data in (
    f"POST {path} HTTP/1.1\r\nHost: hooks.injazedu.co\r\nX-Hub-Signature-256: sha256={signature}\r\n"
    f"Content-Length: 9000\r\n\r\n{words}",          # Hangs up half-way.
    f"{words} {token}\r\n\r\n",                       # Not HTTP.
    f"GET {path} HTTP/9.9\r\nHost: hooks.injazedu.co\r\n\r\n",
    f"GET {path}{token * 900} HTTP/1.1\r\nHost: hooks.injazedu.co\r\n\r\n",
    f"GET {path} HTTP/1.1\r\nHost: hooks.injazedu.co\r\nX: {words * 900}\r\n\r\n",
    f"GET {path} HTTP/1.1\r\nHost: hooks.injazedu.co\r\nContent-Length: {token}\r\n\r\n",
):
    for port in (int(http), int(https)):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            with context.wrap_socket(raw, server_hostname="hooks.injazedu.co") if port == int(https) else raw as s:
                s.sendall(data.encode())
                if "9000" not in data:
                    s.settimeout(5)
                    try:
                        s.recv(100)
                    except OSError:
                        pass
PY
say "half a body, not HTTP, a broken header, a line too long" "sent"
seq 1 700 | sed "s|.*|url = \"$hook?$query=$token\"|" > "$work/many"
refused="$(site_curl --parallel --parallel-max 60 -K "$work/many" -w '%{http_code}\n' | grep -c '429$' || true)"
[ "$refused" -gt 0 ] && say "700 calls at once: refused with 429" "$refused" || { say "700 calls at once" "none refused  <-- WRONG"; failed=1; }
sleep 4

echo "== Q4 Postgres fails"
docker pause "$n-postgres" >/dev/null;   expect "frozen" 503 "$(post)"; docker unpause "$n-postgres" >/dev/null
psql -c "REVOKE INSERT (body) ON inbound_events FROM ai_ingress"; expect "without the right" 503 "$(post)"
psql -c "GRANT INSERT (body) ON inbound_events TO ai_ingress"
drop="SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE usename = 'ai_ingress'"
psql -c "ALTER ROLE ai_ingress NOLOGIN" -c "$drop" >/dev/null;    expect "the login is closed" 503 "$(post)"
psql -c "ALTER ROLE ai_ingress LOGIN"
docker run --rm --network "$n" -v "$work/drill/vault/ingress:/run/secrets/vault:ro" --user "$(id -u):$(id -g)" --name "$n-wrong" -d \
  -e "DATABASE_URL=postgresql+psycopg://ai_ingress:$wrong_password@postgres/postgres" \
  "$image" python -m app.ingress_main >/dev/null
sleep 2
docker exec "$n-wrong" python -c "
import urllib.request, urllib.error
try: urllib.request.urlopen('http://127.0.0.1:8080/health')
except urllib.error.HTTPError as e: print('  a wrong password' + ' ' * 42, e.code)"
docker logs "$n-wrong" > "$work/wrong.log" 2>&1; docker rm -fv "$n-wrong" >/dev/null

echo "== Q5 Postgres refuses the row"
psql -c "ALTER TABLE inbound_events ADD CONSTRAINT planted CHECK (body ->> 'text' = '') NOT VALID"
refuse_row() {
  body="{\"text\": \"$words\", \"n\": \"$1\"}"; signature="$(sign "$body")"; planted+=("$signature"); post
}
expect "a CHECK" 503 "$(refuse_row 1)"
bad_json() {
  docker exec "$n-ingress" python -c "
import os, psycopg
with psycopg.connect(os.environ['DATABASE_URL'].replace('+psycopg', '')) as c:
    try: c.execute('SELECT CAST(%s AS jsonb)', ['{\"text\": \"$words'])
    except psycopg.DataError as e: print(type(e).__name__)"
}
expect "JSON that it cannot read" InvalidTextRepresentation "$(bad_json)"
psql -c "ALTER TABLE inbound_events DROP CONSTRAINT planted"

echo "== Q7, Q8 the key or a sealed value is broken"
restart() { # The service keeps an opened list, so that each case starts it again.
  docker restart -t 5 "$n-ingress" >/dev/null
  until docker exec "$n-ingress" python -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8080/health')" 2>/dev/null; do sleep 0.5; done
  reload
}
good="$(cat "$key_file")"
for broken in "" "${good}00" "$(secret)$(secret)"; do
  printf '%s' "$broken" > "$key_file"; restart
  expect "a key file with ${#broken} characters that does not fit" 404 "$(post)"
done
mv "$key_file" "$key_file.gone"; restart; expect "no key file" 404 "$(post)"; mv "$key_file.gone" "$key_file"
printf '%s' "$good" > "$key_file"
psql -c "UPDATE vault_sealed SET sealed = sealed || '\x00'"; restart; expect "damaged sealed values" 404 "$(post)"
psql -c "UPDATE vault_sealed SET sealed = substr(sealed, 1, length(sealed) - 1)"; restart; expect "repaired" 200 "$(post)"
psql -c "REVOKE SELECT ON open_webhook_addresses FROM ai_ingress"
docker restart -t 5 "$n-ingress" >/dev/null; sleep 2; reload
expect "the addresses cannot be read" 503 "$(post)"
psql -c "GRANT SELECT ON open_webhook_addresses TO ai_ingress"; restart

echo "== Q9 an app that has sent too much (specs/023 contracts/receiving.md X1)"
# The bodies here hold a customer's name, number and words, a file's name and address, as Meta's do.
body="{\"name\": \"$words\", \"wa_id\": \"$words\", \"filename\": \"$words.pdf\", \"url\": \"https://lookaside.example/$words\"}"
signature="$(sign "$body")"; planted+=("$signature")
expect "below its limit" 200 "$(post)"
psql -c "INSERT INTO meta_app_load (app_id, over_since) SELECT id, now() FROM meta_apps"
restart; expect "over it" 503 "$(post)"
psql -c "DELETE FROM meta_app_load"; restart; expect "below it again" 200 "$(post)"

echo "== Q2 the service fails"
docker pause "$n-ingress" >/dev/null;    expect "frozen" 504 "$(shake "")"; docker unpause "$n-ingress" >/dev/null
site "proxy_bind 10.9.9.9;" "error_log /dev/null crit;"; reload
expect "nginx cannot open a connection" 500 "$(shake "")"
site "" "error_log /dev/null crit;"; reload
docker stop "$n-ingress" >/dev/null
stopped="$(shake "")"
[[ "$stopped" = 50[24] ]] && say "stopped" "$stopped" || { say "stopped" "$stopped  <-- WRONG"; failed=1; }
docker stop "$n-postgres" >/dev/null; docker start "$n-ingress" >/dev/null; sleep 2
reload  # Here the container may have a new address. On the server it is always 127.0.0.1.
expect "Postgres stopped" 503 "$(post)"

collect() {
  { docker logs "$n-nginx"; docker exec "$n-nginx" cat /var/log/nginx/injazedu-ai-hooks.log
    echo; } > "$work/nginx.log" 2>&1
  docker logs "$n-ingress" > "$work/ingress.log" 2>&1
  docker logs "$n-postgres" > "$work/postgres.log" 2>&1
}
found() { # how often any planted word stands in a log
  local file="$1" word total=0
  for word in "${planted[@]}"; do total=$((total + $(grep -cF -- "$word" "$file" || true))); done
  echo "$total"
}

echo "== search"
collect
for log in nginx ingress wrong postgres; do
  lines="$(wc -l < "$work/$log.log" | tr -d ' ')"
  expect "planted words in the $lines lines of $log" 0 "$(found "$work/$log.log")"
done
# The failures must really be in the logs, or the zeros above mean nothing.
for line in "nginx: 504 " "nginx: 500 " "nginx: 429 " "nginx: 413 " "ingress:(TimeoutError)" \
  "ingress:(OperationalError)" "ingress:(IntegrityError)" "ingress:(ProgrammingError)" \
  "wrong:(OperationalError)" "postgres:violates check constraint" "postgres:invalid input syntax for type json"; do
  grep -qF -- "${line#*:}" "$work/${line%%:*}.log" || { say "no line with '${line#*:}' in ${line%%:*}" "WRONG"; failed=1; }
done

echo "== the search can fail: both protections off"
docker start "$n-postgres" >/dev/null
until docker exec "$n-postgres" pg_isready -qh 127.0.0.1; do sleep 0.5; done
psql -c "ALTER ROLE ai_ingress RESET log_error_verbosity"
bad_json >/dev/null
site "proxy_bind 10.9.9.9;" "error_log /var/log/nginx/error.log crit;"; reload; shake "" >/dev/null
collect
for log in nginx postgres; do
  count="$(found "$work/$log.log")"
  [ "$count" -gt 0 ] && say "$log without its protection: found" "$count" || { say "$log" "nothing found  <-- WRONG"; failed=1; }
done

[ "$failed" -eq 0 ] || { echo "FAILED" >&2; exit 1; }
echo "OK: no planted word in any log"
