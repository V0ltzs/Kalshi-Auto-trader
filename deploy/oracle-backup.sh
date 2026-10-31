#!/usr/bin/env bash
# Run as the authorized host operator; no pruning, halt reset or paper START.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>"${KALSHI_BACKUP_LOCK_FILE:-/var/lock/kalshi-oracle-backup.lock}"
flock -n 9 || exit 1
was_running=$(./deploy/oracle-compose.sh ps --status running --services backend)
restart_backend() {
  if [[ "$was_running" == backend ]]; then
    ./deploy/oracle-compose.sh up -d --no-deps backend
  fi
}
trap restart_backend EXIT
./deploy/oracle-compose.sh stop backend
./deploy/oracle-compose.sh run --rm -T --no-deps backend python scripts/recovery.py backup
