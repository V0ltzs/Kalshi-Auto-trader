#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install --no-deps -e .
npm --prefix frontend ci --cache "${KALSHI_NPM_CACHE:-/tmp/kalshi-npm-cache}"
.venv/bin/python scripts/init_local.py
