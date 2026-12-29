#!/usr/bin/env bash
# The keys of the channels' secrets on this server (PF-M4b; specs/022 quickstart.md §2). The commands
# are in scripts/vault_keys.sh:
#
#   scripts/prod/vault-keys.sh prepare | create | status | rotate <reader> | new <reader>
set -euo pipefail
cd "$(dirname "$0")/../.."
DC=scripts/prod/dc VAULT_ROOT="$(dirname "$PWD")/secrets/vault" exec scripts/vault_keys.sh "$@"
