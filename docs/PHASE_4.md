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

Validation and continuous-operation evidence will be recorded here as the
dashboard and real-data smoke checks complete. No profitability is established.
