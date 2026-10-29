#!/usr/bin/env bash
set -euo pipefail
# Native single-host service only; run as the authorized backup-service operator.
was_active=false
if systemctl is-active --quiet kalshi-paper.service; then
  was_active=true
  systemctl stop kalshi-paper.service
fi
finish() {
  if "$was_active"; then systemctl start kalshi-paper.service; fi
}
trap finish EXIT
# The restarted application always boots PAPER OFF and retains the emergency halt.
exec_python=/opt/kalshi-quant/.venv/bin/python
"$exec_python" /opt/kalshi-quant/scripts/recovery.py backup --prune
