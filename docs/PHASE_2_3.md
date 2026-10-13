# Phases 2–3 implementation and evidence

## Delivered code and public-data workflow

Normalized, timestamped game/results, team statistics, injury/roster, and bookmaker odds records are persisted in SQLite with feed audit runs. Public-source files retain full SHA-256 digests and source URLs. Invalid/unresolved NBA teams, exhibitions, future zero scores, nonfinite statistics, missing injury status coverage, and scrambled provider responses are rejected. Last-known-good rows survive provider failures; stale data cannot silently qualify a forecast.

Public feeds verified here:

| Source | Actual coverage prepared | Attribution |
| --- | --- | --- |
| nflverse/nfldata schedules/results | 7,548 NFL games, 1999 onward, including scheduled games; final results through 2026-10-12 | Lee Sharpe/nflverse; factual schedule/result archive |
| nflverse team statistics | 32 teams, current completed 2026 weeks, including passing/rushing EPA and rates with explicit denominators | nflverse-data, CC BY 4.0 |
| SportsDataverse NBA schedules | 20,350 regular-season/playoff historical and scheduled games across 2012–2027; final results through 2026-06-13 | SportsDataverse/hoopR, original ESPN result source |
| SportsDataverse NBA team boxes | 30 NBA teams, latest completed season; scoring, rebounds, turnovers, estimated possessions and offensive/defensive/net ratings | SportsDataverse/hoopR, published box-score archive |

Loader sources and asset routes were checked against the maintainers' published R loader code. NBA unresolved Cup/play-in placeholders are excluded instead of assigning invented teams. Possession-based ratings are estimates from `FGA − ORB + TO + 0.44 × FTA`, not a claim of official possession counts. Raw archives are retained locally, not redistributed in this repository. Source attribution/licenses remain applicable to downstream use.

Licensed adapters are implemented for SportsDataIO production schedules/statistics/player injury fields and The Odds API US moneyline quotes. Parsing, complete outcome sets, header/query authentication, absent credentials, trial rejection, and credential redaction are fixture-tested. **Production injury/odds responses and current provider contracts are not yet verified:** this environment has no keys, and the provider documentation/API domains remain blocked by the current egress proxy. Required secret bindings and network destinations have been saved in the environment draft. No subscription was purchased or trial data represented as real statistics.

## Independent forecasting

Separate NFL/NBA models use previous actual game results. Features are Elo difference, recent margin/scoring/defense differences, recent win-rate difference, rest, home advantage, history coverage, and conjugate Beta(2,2) posterior strength difference. Elo updates after results become available. Both teams' win outcomes are labeled separately; an NFL tie is a non-win for each team. Exchange prices, sportsbook odds, upstream Elo columns, and upstream predictions are excluded.

The fixed-weight ensemble combines Elo, regularized logistic regression, CPU XGBoost, and Beta strength. It uses sigmoid calibration on a separate later season. An additional later season estimates probability-bin uncertainty with Wilson bounds and Beta Monte Carlo draws; sample counts are reduced conservatively for paired team observations. Model disagreement widens bounds. YES/NO lower bounds are stored separately. Sparse uncertainty bins return a broad [0,1] interval, never an invented 95% confidence claim.

Three expanding walk-forward folds keep training, calibration, uncertainty, and testing seasons disjoint and ordered. Hyperparameters/weights are fixed ahead of evaluation. Latest partitions:

| League | Training through | Calibration | Uncertainty | Test | Test games | Brier | Log loss | Calibration error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NFL | 2022 | 2023 | 2024 | 2025 | 285 | 0.22745 | 0.64653 | 0.03558 |
| NBA | 2023 | 2024 | 2025 | 2026 | 1,316 | 0.21006 | 0.60880 | 0.00607 |

Both passed the configured overall skill/calibration policy: sufficient full-season evaluation, Brier/log loss better than a training-prior home/away baseline, and ECE <=0.08. **Neither produced a held-out prediction whose conservative bound reached 95%.** The application therefore has no evidence of a profitable high-confidence strategy and makes no 95%-reliability claim. Full fold reports, source lineage, and artifact hashes are in [reports/phase23_models.json](reports/phase23_models.json).

Actual upcoming NFL/NBA schedule forecasts and 56 independent NFL rows in a real Kalshi page were checked. A full default local scan returned 969 markets and zero automatic paper trades. Predictions no longer fall back to exchange prices. Unmatched contracts and missing models are explicitly unavailable with zero actionable conservative probability.

Current predictions remain provisional when statistics/roster/injuries are incomplete or stale, injuries cannot be quantified, model evaluation is old, or uncertainty samples are insufficient. Basic win models do not invent trained injury/weather/lineup/EPA effects. Advanced team summaries are ingested and displayed; learned advanced-stat coefficients need matching point-in-time historical feature coverage. Pregame game-winner models do not support spreads, totals, props, preseason, or live-game targets.

Historical archives are retrospective, not historical live snapshots. NFL final-result availability is conservatively imputed six hours after kickoff; date-only legacy sources wait until the following day; NBA scheduled timestamps use a four-hour availability delay. The feature replay honors supplied availability times and prevents each target's own scores or future results from entering its predictors. These assumptions must be replaced with verified archived release times for execution-grade backtesting; reported results are prediction evaluation, not simulated trading profit.

## Risk changes

Fixed original 70% allocation/30% reserve, 1% trade limit, 3% event limit, 95% conservative probability, 2% net ROI, no leverage, and paper-only operation remain enforced. Models/calibration alone do not bypass any gate.

Open holdings are valued at executable bid depth less estimated exit fees. Shared depth is consumed once across lots; unavailable liquidity has zero liquidation value. Missing/stale verification halts orders. Daily equity includes realized and unrealized P/L, with a persisted UTC-day high-water drawdown stop at 5%. Baselines roll forward using previous known liquidation values; exact midnight equity depends on observation cadence.

Mapped contracts share both a canonical game group and team/ISO-week groups. Gross acquisition cost aggregates across distinct Kalshi event IDs. There is no assumed hedge netting. Per-trade sizing uses the tightest reserve/allocation/liquidity/event/group constraint, with conservative post-trade equity. Correlation metadata missing from legacy/unmodeled holdings blocks automatic eligibility until it is reconciled. This conservative grouping is not a learned covariance/portfolio-optimization model.

Financial transactions, duplicate protection, persistent halts, safe restart, paper settlement reconciliation, and protected reserve are retained. The scanner refreshes marks on a separate 15-second loop; API orders refresh open holdings before sizing. A stopped or failed scan cancels outstanding requests.

## Tests and runtime outcomes

- 60 pytest tests passed, including all original tests and new provider, future-data/leakage, calibration partition, model integrity, price independence, asymmetric NO, unrealized loss, stale marks, UTC rollover, shared-depth, and concurrent correlated-exposure checks.
- The original reserve-concurrency test now uses a zero-spread fixture to isolate reserve/allocation limits from the independently tested unrealized drawdown stop. Its financial assertions remain intact.
- Two Chromium Playwright tests passed against the actual local backend, including model cards sourced from backend reports.
- TypeScript/production build, Ruff, dependency consistency, repeat frozen installation, and real NFL/NBA temporary paper fill/restart checks passed.
- An upstream Starlette/httpx test-client deprecation warning remains; no tests were disabled/skipped or replaced with zero-test runs.
- No real-money order, deposit, account activation, or real Kalshi account operation was performed.

## Required outside configuration and remaining scope

Enter `SPORTSDATAIO_API_KEY` and `ODDS_API_KEY` securely, confirm production NFL/NBA entitlement, apply the saved provider network access, and rerun licensed-feed checks before claiming current injuries or sportsbook integration works. `SPORTSDATAIO_PRODUCTION_ACCESS` defaults to false; never enable it for scrambled trial data. Existing provider bindings are preserved.

Required custom additions preserve existing Kalshi access: `sportsdata.io`, `api.sportsdata.io`, `the-odds-api.com`, `api.the-odds-api.com`, and `projects.fivethirtyeight.com` (legacy archive/documentation investigation; primary NBA ingestion uses published GitHub assets). Public dataset access uses existing GitHub/raw/release-asset presets.

Artifact/data files are ignored local preparation outputs; their existence in this machine does not prove cloud publication or restoration into a new task. Publish the prepared environment snapshot to retain them, or rerun the documented ingestion/training commands in a fresh checkout.

Next work includes verified licensed feed contracts/coverage, point-in-time advanced/injury feature archives, training those features, weather/lineups, statistically stronger high-confidence evaluation, execution-grade historical backtesting, portfolio optimization, versioned production migrations, PostgreSQL service validation, and production authentication. Live trading remains absent. The full specification remains authoritative; credential-blocked integrations and these limitations are not represented as completed runtime capabilities.
