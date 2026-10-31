#!/usr/bin/env bash
# Operator-only helper; never starts services implicitly or reads runtime secret values.
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose --env-file "${KALSHI_COMPOSE_ENV_FILE:-/etc/kalshi-paper/compose.env}" \
  -f deploy/compose.yaml -f deploy/compose.oracle.yaml "$@"
