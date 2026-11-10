#!/usr/bin/env bash
# Run as the authorized host operator; no pruning, halt reset or paper START.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>"${KALSHI_BACKUP_LOCK_FILE:-/var/lock/kalshi-oracle-backup.lock}"
flock -n 9 || exit 1
backup_args=()
case "${KALSHI_BACKUP_PRUNE_VERIFIED:-false}" in
  true) backup_args+=(--prune) ;;
  false) ;;
  *) echo 'Invalid verified-backup pruning setting' >&2; exit 1 ;;
esac
export_directory=${KALSHI_BACKUP_EXPORT_DIRECTORY:-}
if [[ -n "$export_directory" ]]; then
  if [[ "$export_directory" != /* || ! -d "$export_directory" || -L "$export_directory" || "$(stat -c %a "$export_directory")" != 700 ]]; then
    echo 'Backup export requires an existing absolute private mode-0700 directory' >&2
    exit 1
  fi
fi
was_running=$(./deploy/oracle-compose.sh ps --status running --services backend)
restart_backend() {
  if [[ "$was_running" == backend ]]; then
    ./deploy/oracle-compose.sh up -d --no-deps backend
  fi
}
trap restart_backend EXIT
./deploy/oracle-compose.sh stop backend
./deploy/oracle-compose.sh run --rm -T --no-deps backend python scripts/recovery.py backup "${backup_args[@]}"
if [[ -n "$export_directory" ]]; then
  ./deploy/oracle-compose.sh cp backend:/var/backups/kalshi-paper/. "$export_directory/"
fi
