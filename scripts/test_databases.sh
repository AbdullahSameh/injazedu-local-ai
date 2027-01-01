#!/usr/bin/env bash
# Fresh test databases at the newest revision (docs/plan/side/test-issue.md, D2).
#
#   scripts/test_databases.sh python 4    injaz_ai_test_gw0 … _gw3, one for each process of pytest
#                                         (apps/ai-api/tests/support/worker.py)
#   scripts/test_databases.sh panel 4     injaz_ai_test with what the panel's tests need, and its copies
#                                         _php1 … _php4, one for each process of ParaTest
#                                         (apps/ai-control/tests/bootstrap.php)
#
# The tests of a parallel run may not share one: pytest's commit, and the panel's lock each other.
# Nobody but a test run uses these databases, so each run may throw them away.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/test_env.sh
require_test_database
export DC="docker compose -f infra/docker-compose.yml --env-file .env"
user="$(_from_file POSTGRES_USER .env)"
psql() { $DC exec -T postgres psql -qAt -v ON_ERROR_STOP=1 -U "$user" -d postgres "$@"; }

for_whom="${1:?python or panel}" many="${2:?how many}"

# What `make up` does on an empty volume, for each name.
make_empty() {
  local name
  for name in "$@"; do
    { echo "SET client_min_messages = warning; DROP DATABASE IF EXISTS $name WITH (FORCE);"
      sed "s/injaz_ai_test/$name/g" infra/postgres/initdb/02-test-database.sql; } | psql
  done
  scripts/ingress_role.sh "$@" > /dev/null
}

to_head() { # Its output only if it fails: Alembic names every revision.
  local said
  said="$(cd apps/ai-api && MIGRATOR_DATABASE_URL="${TEST_DATABASE_URL%/*}/$1" uv run alembic upgrade head 2>&1)" \
    || { echo "$said" >&2; echo "test_databases.sh: $1 did not reach the newest revision" >&2; return 1; }
}

case "$for_whom" in
  python)
    names=() waiting=()
    for ((n = 0; n < many; n++)); do names+=("injaz_ai_test_gw$n"); done
    make_empty "${names[@]}"
    for name in "${names[@]}"; do to_head "$name" & waiting+=($!); done
    for job in "${waiting[@]}"; do wait "$job"; done
    ;;
  panel)
    make_empty injaz_ai_test
    to_head injaz_ai_test
    (
      cd apps/ai-api
      export MIGRATOR_DATABASE_URL="${TEST_DATABASE_URL%/*}/injaz_ai_test"
      # ai_control cannot insert or suspend tenants.
      uv run python -m app.scripts.tenancy create-tenant --slug leakage-two --name "Leakage two" --synthetic
      uv run python -m app.scripts.tenancy create-tenant --slug leakage-suspended --name "Leakage suspended" --synthetic
      uv run python -m app.scripts.tenancy set-status --slug leakage-suspended --status suspended
      # D-PF-60: only the migrator can seed a non-governance pair for PHP's agent switches.
      uv run python -m tests.support.php_seed
    ) > /dev/null
    for ((n = 1; n <= many; n++)); do
      psql -c "SET client_min_messages = warning" -c "DROP DATABASE IF EXISTS injaz_ai_test_php$n WITH (FORCE)" \
        -c "CREATE DATABASE injaz_ai_test_php$n TEMPLATE injaz_ai_test"
    done
    ;;
  *) echo "test_databases.sh: python or panel, not $for_whom" >&2; exit 1 ;;
esac
echo "  ready"
