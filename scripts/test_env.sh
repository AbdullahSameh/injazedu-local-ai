# The settings of a test run. Sourced from the repository's root by check.sh, test.sh and test_php.sh.
#
# Each connection variable falls back to its value in .env / .env.testing, but an already-exported
# value (e.g. `TEST_DATABASE_URL=... make check`, used to prove the guard aborts — SC-010) always
# wins. Never unconditionally re-source the file over an operator's explicit override.

# Never on production: the suite starts its own Dramatiq worker on localhost Redis and resets a test
# schema (docs/runbooks/production-deployment.md §12).
if grep -qs '^DEPLOYMENT_ENV=production' .env; then
  echo "$(basename "$0"): refused on production (.env has DEPLOYMENT_ENV=production)" >&2
  exit 1
fi

_from_file() {
  local var="$1" file="$2"
  grep "^${var}=" "$file" 2>/dev/null | head -1 | cut -d= -f2-
}

: "${DATABASE_URL:=$(_from_file DATABASE_URL .env)}"
# REDIS_URL in .env names the docker-compose service ("redis"), for the containers that share
# its network — it does not resolve from the host running this script. pytest talks to the same
# Redis over its published port instead (mirrors TEST_DATABASE_URL vs. DATABASE_URL, above), and in a
# database of its own: development's workers would take the tests' tasks (pytest refuses database 0).
: "${REDIS_URL:=redis://localhost:6379/1}"
: "${AI_APP_PASSWORD:=$(_from_file AI_APP_PASSWORD .env)}"
: "${AI_CONTROL_PASSWORD:=$(_from_file AI_CONTROL_PASSWORD .env)}"
: "${AI_INGRESS_PASSWORD:=$(_from_file AI_INGRESS_PASSWORD .env)}"
: "${TEST_DATABASE_URL:=$(_from_file TEST_DATABASE_URL .env.testing)}"
export DATABASE_URL REDIS_URL AI_APP_PASSWORD AI_CONTROL_PASSWORD AI_INGRESS_PASSWORD TEST_DATABASE_URL

# Before anything is emptied (Principle II): the same rule that pytest applies to itself.
require_test_database() {
  (cd apps/ai-api && uv run python -c '
import os, sys
from app.infrastructure.test_safety import check_test_database_url, check_test_redis_url
reason = check_test_database_url(os.environ["TEST_DATABASE_URL"], os.environ["DATABASE_URL"])
reason = reason or check_test_redis_url(os.environ["REDIS_URL"])
sys.exit(reason and f"Refusing to run the tests: {reason}")')
}
