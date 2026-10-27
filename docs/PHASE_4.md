# Autonomous paper trading

Phase 4 adds a database-owned automatic trading switch, single-worker lease,
restart-OFF fencing, monitored analysis/heartbeat/maintenance/data jobs, durable
paper requests, a second executable book after simulated latency, append-only
quotes/equity, and independently verified settlement diagnostics. Existing
Phase 1–3 manual research and paper controls remain available.

The automatic switch controls bot orders. Emergency STOP also blocks manual
paper experiments. STOP cancels pending bot requests without selling holdings.
Startup never clears an account halt and always requires a new explicit START.
All original probability, ROI, allocation, reserve, trade/event, correlation,
liquidity, freshness, data-quality and daily-loss gates remain enforced.

Run one backend process per database. A second process cannot take an active
lease; a crash can delay restart by up to the lease duration. Ingestion and
model loading continue independently of the browser. No automatic retraining
or model-parameter optimization is performed.

Paper fills are displayed second-book IOC approximations with configurable
latency, limit prices, partial fills, conservative per-level fee rounding and
atomic risk checks. They do not establish exchange queue priority or guarantee
real fills. The runtime checks the reviewed fee PDF hourly; changed/unavailable
documents fail closed. Historical fee-coverage dates are not extended by this.

Performance is simulated, after modeled costs. Weekly/monthly equity profit
requires a recorded, complete observation within 60 seconds before the UTC
period boundary; otherwise it is unavailable. Daily profit uses the existing
persisted ledger baseline, which can approximate midnight. Maximum drawdown
uses actual recorded equity and the initial-cash baseline, with Decimal division.
Only real observations are charted; missing paths are not reconstructed.

The financial transaction rechecks request status, process owner, lease and
authorization generation before a bot fill. Source/worker failures also latch
authority OFF in memory before attempting a database write. Emergency STOP
latches both bot and manual execution; a recovered heartbeat persists a halt
that could not be written during an outage. Only a successful explicit paper
reset clears the emergency latch; it never grants automatic START authority.

## Dashboard and APIs

The dashboard shows server-confirmed automatic ON/OFF, emergency STOP, explicit
halt reset, scan frequency, heartbeat and job status. Tokens remain in memory;
browser refresh reads persisted bot state without storing the token. START is
never optimistic: an authentication/risk rejection leaves the switch OFF.
Holdings and selection history include modeled entry cost/fees, realized P&L,
ROI, slippage and immutable selection rationale. Independent YES/NO watchlists
include high-conservative-probability, positive-EV, NFL, NBA, eligible and rejected
side-specific candidates, with current-depth coverage and exact gate reasons.
Licensed consensus is comparison-only and disappears when stale/unavailable.

| API | Behavior |
| --- | --- |
| `GET /api/bot` | Owned-worker heartbeat, authority, halt, pending count and job status |
| Authenticated `POST /api/bot` | Explicit automatic paper ON/OFF and optional 30–3,600 second cadence |
| `GET /api/performance?window=24h\|7d\|30d\|all` | Observed account/period/ROI/fee/chart/calibration evidence |
| `GET /api/opportunities?category=eligible` | Both sides assessed; category counts, bounded rows and coverage |
| `GET /api/paper/attempts` | Most recent 100 pending/filled/partial/cancelled/rejected paper requests |

All earlier research, model-training, manual-paper, risk, scan, mark, reconciliation
and control APIs remain available. `/api/live/enable` still returns HTTP 403.
No real-account/order/deposit endpoint was added.

## Executed validation, October 27, 2026

All 167 backend tests pass, including all 120 original tests. The frontend
production build, five Chromium tests, Python lint, frontend formatting checks,
dependency consistency and diff checks pass. The drawdown regression asserts
the exact Decimal `200 / 1100` ratio (not a four-decimal approximation), and an
initial $1,000 → $900 → $1,000 path retains the observed 10% drawdown. Period
tests reject an old, distant observation as a weekly/monthly boundary. Safety
fixtures prove that the background worker can fill a fully qualifying synthetic
forecast, and that STOP, emergency STOP, restart, duplicate/concurrent requests,
database outages, stale data, fee changes and changed settlements fail safely.
Fixture trades are not actual strategy results.

The final isolated actual-data run lasted **91.2 seconds**, completed three
scan cycles and recorded six real NFL/NBA books with verified winner rules and
the reviewed PDF hash. Heartbeats advanced; authenticated START/STOP, pending
cancellation, safe shutdown and restart-OFF passed without a browser. It recorded
two actual equity observations, zero paper trades and zero simulated profit.
The retained account remained halted with $1,000 cash, $700 allocation, $300
reserve and no trades, before and after. See the committed
[continuous evidence](reports/phase4_continuous.json) and
[validation summary](reports/phase4_validation.json).

Browser tests passed with running collection workers and with a test-owned
backend. Playwright-owned backends disable external background collection to
keep CI independent of provider uptime; no assertions or safety gates are
disabled. Worker behavior is covered by backend tests and the separate actual
read-only continuous run. UI mutation-protocol fixtures intercept controls and
never toggle the retained real development account.

## Remaining limitations

The restored filesystem contained the earlier committed code and halted ledger,
but no trained model artifacts. This phase did not silently train replacements
or recover the lost uncommitted workspace. Existing ingestion/training commands
remain available; absent models display unavailable probabilities and cannot
qualify. Earlier held-out model reports remain historical evidence, not current
runtime model readiness.

Actual public data ingestion succeeded: 7,548 NFL and 20,350 NBA game records,
plus 32 NFL/30 NBA team-stat summaries. Both provider bindings were present,
but The Odds API returned HTTP 401 and SportsDataIO production entitlement was
not confirmed. Injury coverage and current sportsbook consensus are unavailable.
No injury status, missing statistic, odd, probability or fill was invented.

The short run does not prove 24/7 uptime, economic model quality, exchange fills,
or profitable out-of-sample execution after costs. There are no qualifying real
strategy trades in this run. The systemd template passed syntax verification
with local user/path substitutions but was not installed. Dedicated-host
deployment, PostgreSQL, long-running load and disk-full behavior remain untested.
Historical quote/depth/feature availability and fee-document limits from earlier
phases still apply. The authoritative master specification remains unchanged.
