#!/usr/bin/env bash
# PF-M6b: run before deploying 0014 (specs/015-pf-m6b-retention-engine/quickstart.md §2).
set -euo pipefail
cd "$(dirname "$0")/../.."

env_value() { grep "^$1=" .env | head -1 | cut -d= -f2-; }
scripts/prod/dc exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$(env_value POSTGRES_USER)" -d "$(env_value POSTGRES_DB)" \
  < infra/postgres/retention-role.sql
