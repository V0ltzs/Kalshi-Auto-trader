# Phase 4: autonomous paper operation

This rebuild starts at remote `main` commit `54c5b7c8cffa1dd45c788730e3834eaa263525b1`.
Changes are delivered on `phase4-rebuild`. The inaccessible workspace was not
reset or deleted. Work uses a separate clone and a separate database.

## Run locally

```bash
./scripts/install.sh
./scripts/start_backend.sh
# In a separate terminal:
npm --prefix frontend run dev
```

Installation preserves an existing `.env`. Set a private `CONTROL_TOKEN` of at
least 24 characters; `scripts/init_local.py` generates one for new installations.
Enter it in the dashboard's password field. The dashboard keeps it only in memory.
Keep the backend bound to localhost, or put it behind an authenticated HTTPS
reverse proxy. Do not publish the token, private database, or provider credentials.

Use **START AUTO-TRADING** to authorize automatic paper fills and start the server's
scanner/marking tasks. Closing the dashboard does not stop them. **STOP
AUTO-TRADING** revokes automatic authorization immediately; read-only scanning
and position valuation continue. It does not liquidate positions. The separate
**Stop scanner** control revokes automatic authorization and stops those tasks.
**Emergency stop** first revokes authorization and persists the existing account
halt, then cancels background tasks. It retains positions.

A prior emergency/data/drawdown halt is never cleared by START, a successful scan,
a heartbeat, or a restart. After investigating the cause, the separate authenticated
**Resume paper trading** control requires a successful recent scan and fresh
portfolio marks. It clears the account halt only on explicit operator request;
it does not enable automatic trading. START remains a separate action.

The existing explicitly requested manual paper experiment remains available
independently of autonomous authorization. It requires its own authenticated
submission and provisional acknowledgement when applicable. STOP, emergency,
and restart also invalidate manual requests already being prepared. Thus OFF
means automatic execution is OFF; a new explicit manual experiment is a separate
operator instruction. All ledger risk protections still apply.

## Configuration and worker lifetime

- `SCAN_INTERVAL_SECONDS`: at least 30 seconds, default 60. It is the delay after
  completing a scan, not a guaranteed wall-clock schedule.
- `WORKER_AUTOSTART=true`: start read-only scanning and marking with the backend.
  Default in code is false for compatibility; the example production configuration
  enables it. Neither setting restores automatic authorization after a restart.
- `BOOK_SAMPLES_PER_LEAGUE`: 0–5, default 1. Rotate through NFL and NBA contracts
  to collect bounded executable evidence without requiring qualifying forecasts.
- `KALSHI_REQUESTS_PER_SECOND`: greater than zero, at most 5; default 2.
- `DATABASE_URL`: SQLite for one local service; PostgreSQL driver support is
  inherited. Phase 4 has not established PostgreSQL integration validation.
- `RESEARCH_DIRECTORY`: persistent private forecast/book/model evidence volume.

The worker lives in the FastAPI process. Run exactly **one Uvicorn process with
one worker per account/database**, without development reload in production.
Starting another backend replaces the durable owner and forces authorization OFF;
old workers fail their next heartbeat and their old order tickets cannot fill.
STOP and emergency requests reaching a replaced process still revoke the active
authorization globally; a replaced process cannot START.
This is restart fencing, not a distributed multi-process scheduler. Do not deploy
multiple replicas against the same account.

Heartbeats run every 5 seconds. A ticket older than 30 seconds cannot authorize a
fill. A worker returning after an overdue heartbeat loses its old authorization.
The monitor, scan worker, and mark worker shut down on server termination. Failed
scans halt the account, record an audit event, and retry discovery with exponential
backoff, capped at 15 minutes. A successful retry does not resume trading.
Kalshi HTTP retries preserve the existing rate limiter, shared 429 cooldown,
Retry-After handling, and bounded transport/5xx retries. Marks refresh every 15
seconds when workers run; missing/stale marks fail closed.

`GET /api/health`, `/api/scanner`, `/api/trading`, `/api/performance` expose runtime
health, last successful scan, worker activity, heartbeat, errors, and paper
performance. Scanner timestamps/counters are process-local and restart empty;
authorization, audit events, forecasts, snapshots, trades, and equity history are
persistent. External monitoring should alert on unhealthy heartbeats, stale
successful scans, account halts, and service/process failure.

## Always-on server example

Provision Python 3.12+, Node for building the dashboard, persistent storage, and
outbound access to Kalshi and the specifically licensed sports providers used by
your configuration. Install pinned dependencies, build the frontend, and set
private `.env` values. A Linux systemd service can supervise the backend:

```ini
[Unit]
Description=Kalshi paper research worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=kalshi
WorkingDirectory=/srv/kalshi
EnvironmentFile=/srv/kalshi/.env
Environment=WORKER_AUTOSTART=true
ExecStart=/srv/kalshi/.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
Restart=on-failure
RestartSec=10
TimeoutStopSec=45
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Adapt paths/user, back up the persistent database and research directory, monitor
disk growth, and serve `frontend/dist` through HTTPS with `/api` forwarded to the
local backend. This is a deployment example, not a claim that a server was deployed.
An offline/suspended host cannot scan or trade. Following any service restart the
operator must explicitly authorize START again. Backups and archiving must preserve
historical evidence; the application does not prune it automatically.

## Execution and safety

Every automatic fill rechecks durable owner/generation, authorization, heartbeat,
halt, freshness, model quality/validation, conservative probability, executable
spread/depth, quantity-dependent fees and net ROI, marks, allocation, reserve, and
correlated risk inside the serialized ledger transaction. STOP uses the same
lock. An order committed before STOP obtains that lock is already submitted;
when STOP returns, no earlier preparation ticket can create a new fill.

Automatic orders prohibit duplicate ticker exposure across all prior trades,
including opposite sides. Request IDs retain idempotent replies for already
committed fills without creating a new trade. Final books are fetched after
portfolio marking; prices/fees/limits are recalculated, and actual partial quantity
must still satisfy the expected ROI threshold. Book depth is finite. Fees remain
conservative schedule estimates, not observed paid exchange fees.

The 95% probability and 2% net ROI minimums, 70% allocation ceiling, 30% protected
reserve, 1% per trade, 3% correlated/event exposure, and 5% daily drawdown halt are
preserved. These are limits, not allocation goals. No leverage or martingale is
introduced. Zero qualifying trades is an expected valid outcome. There is no live
order client or live enable path; `/api/live/enable` returns 403.

Finalized positions may settle from verified exchange payout evidence; this is
not discretionary liquidation. Contradictory/future/missing settlement evidence
is rejected. The authenticated reconciliation endpoint remains available.

## Performance and research evidence

`equity_history` records timestamped executable liquidation equity on changes and
at least once per minute while marks/portfolio are observed. Incomplete marks are
flagged and charted as missing. Charts offer 24 hours, 7 days, 30 days, and all time;
collection outages produce gaps, not invented flat paths. Responses are sampled
for display, while drawdown calculations use complete observed records.

Daily P/L is since UTC midnight; weekly/monthly mean trailing 7/30 days. These
periods require a complete boundary observation within two minutes and continuous
observations without gaps over two minutes; otherwise they are null/Unavailable.
All-time P/L is current verified liquidation equity minus the recorded initial
virtual capital. Realized ROI is realized net P/L divided by the acquisition cost
of settled positions; win rate uses settled positions with positive net P/L.
Average expected ROI is the arithmetic mean of recorded conservative expected
returns using actual filled quantities/costs. Total fees include open and settled
fills. Maximum drawdown is the largest unrounded Decimal peak-to-trough fraction
in observed complete equity history; it cannot establish an unobserved earlier
all-time maximum. Display percentages round only for presentation.

`market_snapshots` and `predictions` append timestamped scan evidence. Bounded
samples and execution inspections archive actual books. Existing checksummed
forecast/model/settlement evidence and strict historical replay remain intact.
There is no backfill of forecasts after an outcome is known. Simulated paper
performance is explicitly separate from backtests and unavailable actual live
results. No profitability claim is made.

Current independent models/data must still meet the existing calibration and
critical-data gates; absent injuries, provider entitlements, sufficient tail
calibration, or unambiguous settlement mapping block execution. Summary-only
contracts lack verified depth and show rejection reasons until inspected/sampled.
Both YES and NO opportunities are available with `both_sides=true`; the legacy
markets API defaults to YES for compatibility. NFL/NBA filters and executable
liquidity sorting are available in the dashboard.

## Validation

Run the existing suite and Phase 4 safety tests, production build, browser tests,
lint, and dependency checks:

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check backend scripts
.venv/bin/python -m pip check
npm --prefix frontend run build
npm --prefix frontend test
npm --prefix frontend ls --depth=0
```

The browser suite launches its own backend using `work/browser.db` and a test
control token, never the development account. Install Chromium with
`npx playwright install --with-deps chromium` from `frontend` if necessary.

Run the real-data continuous smoke separately (requires network access):

```bash
mkdir -p work
.venv/bin/python scripts/continuous_smoke.py --development-db /absolute/path/to/existing/paper.db
```

This opens the development ledger read-only to compare halt/cash/reserve, uses a
temporary isolated paper account, reads actual Kalshi NFL/NBA markets/books with
no browser, injects exactly one clearly identified API failure, checks retry/STOP,
and restarts to verify OFF and halt persistence. The isolated account has no
trained sports artifacts; zero trades does not establish qualifying-fill quality
or profitability. Synthetic qualifying fills/races are separately tested as
fixtures. The smoke writes a truthful pass/failure report and never substitutes
fabricated markets when Kalshi is unavailable. Its short run does not establish
24/7 service reliability or provider entitlement.
