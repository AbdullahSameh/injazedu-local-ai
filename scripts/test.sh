#!/usr/bin/env bash
# Runs tests the way `make check` does, all of them or one area.
#
#   scripts/test.sh python                       all, in four processes
#   scripts/test.sh python tests/platform        one area, in one process (N=4 for a large one)
#   scripts/test.sh panel                        all, in four processes
#   scripts/test.sh panel Inbox                  the classes and tests whose name has this
#
# Each run gets fresh databases (scripts/test_databases.sh), so none depends on the run before it.
# Afterwards `vendor/bin/phpunit` in apps/ai-control works by hand too, on injaz_ai_test.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/test_env.sh

which="${1:?python or panel}"
shift
case "$which" in
  python)
    # Options alone (`--durations=20`) still mean all tests.
    case "${1:-}" in "" | -*) processes="${N:-4}" ;; *) processes="${N:-1}" ;; esac
    scripts/test_databases.sh python "$processes"
    cd apps/ai-api
    # The parts are in tests/support/worker.py.
    uv run pytest -n "$processes" --dist loadgroup "$@"
    ;;
  panel)
    # The panel runs PHP 8.4 (Dockerfile, Dockerfile.prod); testing it on an older local PHP proves nothing.
    if ! php -r 'exit(PHP_VERSION_ID >= 80400 ? 0 : 1);'; then
      echo "The panel needs PHP 8.4 or newer; \`php\` here is $(php -r 'echo PHP_VERSION;'). Put php@8.4 first on PATH." >&2
      exit 1
    fi
    if [ $# -eq 0 ]; then
      scripts/test_databases.sh panel 4 # no more: tests/Support/TestDatabaseGuard.php names these four
      cd apps/ai-control
      vendor/bin/paratest --testsuite=Feature --processes=4
    else
      scripts/test_databases.sh panel 0
      cd apps/ai-control
      vendor/bin/phpunit --testsuite=Feature --filter "$1"
    fi
    ;;
  *) echo "test.sh: python or panel, not $which" >&2; exit 1 ;;
esac
