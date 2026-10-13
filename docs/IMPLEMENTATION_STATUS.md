# Implementation status and roadmap

## Phase 1 implemented

- FastAPI research/paper API, health endpoint, OpenAPI documentation, and bearer-token control authorization.
- Async official Kalshi REST discovery: sports series identification, pagination, bounded concurrency, configurable public request rate, shared Retry-After cooldowns, safe read retries, cached snapshots, status/error reporting, and configurable scan interval.
- NFL, NBA, WNBA, and NCAA basketball series classification. Default recurring scans prioritize six NFL/NBA game/spread/total series; use `SCAN_SERIES=[]` for the full universe. UI exposes rules, identifiers, close time, volume, bid/ask quotes, and depth on inspection. Ticker-prefix classification is not a trained sport classifier or structured team/entity resolver.
- Fixed-point dollar pricing and YES/NO bid-to-ask order book normalization. Whole-contract depth is rounded down. Effective event/series quadratic fee metadata is checked for paper orders.
- Explainable Elo, odds conversion/devig, beta-posterior Monte Carlo utility, Brier score, and log loss utilities. These are mathematical building blocks, not trained sports forecasts.
- Provisional market-midpoint forecasts with timestamps, model version, uncertainty haircut, quality score, explanation, and explicit calibration/validation flags.
- Decimal expected value, ROI, break-even probability, fees, maximum gain/loss, and constrained position sizing.
- HIGH-CONFIDENCE VALUE automated paper strategy: all gates must pass, executable prices rechecked, no automatic repeat purchases of previously traded tickers. Current models are provisional, so it executes zero trades.
- Persistent virtual account, fixed initial allocation, 70% ceiling, 30% reserve, conservative per-trade/event limits, realized daily loss halt, risk configuration, emergency stop, partial fills, settlement reconciliation, audit log, and restart recovery.
- SQLite transaction locking and unique request IDs prevent simultaneous fills or replays from overspending. PostgreSQL uses transaction-scoped advisory locking, but that runtime remains untested.
- Responsive React/TypeScript/Tailwind/Recharts dashboard with portfolio overview, scanner filters/sorts/pagination, rejection explanations, market inspection, paper orders, risk controls, scanner controls, settlement reconciliation, and trade history.

## Validation evidence

Current cloud-machine checks (2026-10-13):

- Official `docs.kalshi.com/openapi.yaml` retrieved successfully; endpoints and fixed-point schemas checked against it.
- Full public scan returned 17,798 markets: NFL 11,073; NBA 4,765; WNBA 430; NCAA basketball 1,530. This is one observed snapshot, not a guaranteed future count. The scan took about 156 seconds.
- Real NFL and NBA order books and effective fee multipliers retrieved. Temporary one-contract paper fills succeeded with fees and restart idempotency checked. No real orders were submitted and the development portfolio was unchanged.
- Automated tests cover financial arithmetic, fee rounding/multipliers, YES/NO probability handling, 95% probability and 2% net ROI gates, provisional-model rejection, stale data, discovery/pagination, order book complements, risk settings, fixed allocation/reserve, prior paper positions, per-trade/event exposure, realized daily loss, partial fills, duplicate orders, concurrent reserve protection, crash recovery, control authentication, API data failures, and live-mode rejection.
- Frontend TypeScript/production build and Chromium browser smoke test are part of the checked workflow. See `VALIDATION.md` for final command outcomes.

## Deliberate limitations

No trained or calibrated independent prediction models, historical profitability claims, sports statistics/injuries/weather integrations, account credentials, live account balances, pre-existing real Kalshi positions, or live trading are present. The current virtual account does not represent a user's existing account. Existing paper positions are preserved and counted; authenticated real-position import belongs to Phase 6.

Daily loss enforcement uses realized P/L and equity at cost basis. It does not provide live mark-to-market drawdown protection. Simulated fills model depth, limit prices, fees, and multi-level slippage, but not queue priority, latency, market impact, or contested liquidity between multiple paper clients. No resting paper orders are maintained: unfilled remainders are canceled immediately. The emergency stop therefore has no pending exchange orders to cancel and never liquidates holdings.

Event limits aggregate the same event identifier. Cross-event/team correlations, sportsbook equivalence mapping, advanced diversification, market-streaming WebSockets, full production authentication, rate limits on local API clients, versioned production schema migrations, and durable raw historical market snapshots remain future work. All retrieved prices age naturally; scanning thousands of markets takes longer than the 60-second order-data TTL. Cached stale rows remain visible but are rejected; paper fills always fetch current detail and depth.

The current fee implementation handles quadratic taker fees with metadata overrides. Flat/special schedules and uncertain metadata reject fills. The direct official fee PDF was blocked by the cloud egress proxy during this session; verify the current fee schedule before any future live implementation. No fees or predictions are claimed as live validated.

## Remaining development phases

2. **Sports data:** select authorized/licensed NFL/NBA providers; integrate schedules, results, team/player stats, injuries, rest, weather, and sportsbook odds with timestamps and provenance. Availability, terms, and credentials must be verified first.
3. **AI forecasting:** assemble timestamp-correct historical datasets; walk-forward train league-specific Elo/logistic/boosted-tree/Bayesian/ensemble models; calibrate probabilities; quantify uncertainty; record model versions and validation reports. Do not promote provisional estimates.
4. **Trading intelligence:** settlement-equivalent cross-market comparisons, correlation-aware exposures, Kelly option, diversification, and advanced opportunity ranking.
5. **Backtesting:** historical executable prices, fees, slippage, leakage safeguards, drawdown, calibration, and league/probability-range evaluation. Require actual historical data, never synthetic profitability evidence.
6. **Live trading:** authenticated read-only account integration first; initial available funds and existing positions; explicit session allocation authorization; manual approval; limit orders, cancellations, partial fills, reconciliation, safe recovery, protected reserve concurrency, and separate explicit live activation. Deployment remains blocked until models, data, account access, and safeguards are verified.
7. **Advanced features:** separately validated in-game models, streaming updates, deeper WNBA/NCAA models, notifications, drift monitoring, and retraining governance.

The full specification remains authoritative. No later phase is represented as complete merely because utility functions or dashboard placeholders exist.
