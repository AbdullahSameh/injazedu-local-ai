#!/usr/bin/env bash
# PF-M4a: run once before deploying 0020, and once on a new server after Postgres first runs
# (specs/021-pf-m4a-public-ingress/quickstart.md §2). Postgres keeps running.
set -euo pipefail
cd "$(dirname "$0")/../.."
DC=scripts/prod/dc INGRESS_SECRETS_ROOT="$(dirname "$PWD")/secrets" \
  scripts/ingress_role.sh "$(grep '^POSTGRES_DB=' .env | head -n 1 | cut -d= -f2-)"
