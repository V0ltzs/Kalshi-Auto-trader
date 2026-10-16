# Kalshi Quant AI

NFL/NBA sports research, independent calibrated win models, and safeguarded paper trading. FastAPI/Python backend; React/TypeScript/Tailwind/Recharts dashboard. **Execution stays in paper mode.** No live order, deposit, withdrawal, or real-account management implementation is present.

The authoritative requirements are [PROJECT_SPECIFICATIONS.md](docs/PROJECT_SPECIFICATIONS.md). Phase 2–3 design is in [PHASE_2_3.md](docs/PHASE_2_3.md); the latest probability-tail results, licensed consensus, historical quote replay, and limitations are in [RESEARCH_EXECUTION.md](docs/RESEARCH_EXECUTION.md). See [VALIDATION.md](docs/VALIDATION.md) for executed checks.

## Install and start

Requires Python 3.12+, Node 22+, and npm:

```bash
./scripts/install.sh
./scripts/start_backend.sh
```

In another terminal:

```bash
cd frontend
npm run dev
```

The frontend proxies `/api` to port 8000. Both development servers bind to loopback. Health is `/api/health`; API documentation is `/docs`. Production deployment still needs HTTPS, multi-user authentication, and deployment hardening.

Installation preserves `.env` or creates an ignored file with a random local `CONTROL_TOKEN`. Enter that token in the dashboard to authorize mutations. Tokens must have at least 24 characters. Keep the file private; never commit it or paste keys into chat. No Kalshi key is needed for public market discovery.

## Prepare sports data and models

From repository root:

```bash
.venv/bin/python scripts/research.py ingest
.venv/bin/python scripts/research.py train
.venv/bin/python scripts/research.py status
```

Ingestion downloads published NFL schedules/results and team statistics from nflverse, and NBA schedules/results/box-score summaries from SportsDataverse. It records source URLs, retrieval times, and SHA-256 digests. The NBA archive includes regular-season/playoff games and upcoming schedules; unresolved placeholders and exhibitions are excluded. Historical final scores are replayed only after their conservatively estimated availability. No historical exchange prices or betting profits are fabricated.

Training builds separate NFL/NBA Elo, logistic regression, XGBoost, and Beta-posterior strength ensembles. Sigmoid calibration, uncertainty estimation, and evaluation use distinct later seasons. Three expanding walk-forward folds report Brier score, log loss, reliability bins, calibration error, and conservative-threshold coverage. Models never use Kalshi prices, sportsbook prices, or an upstream Elo forecast as features.

Model files, immutable version copies, source archives, and provenance are retained under ignored `research/`. They are not committed to Git. Cloud publication can retain them in the prepared snapshot. A fresh checkout can reproduce them with the commands above. After CLI training, restart the backend to load the models; dashboard training reloads them under a lock. Artifact SHA-256 and feature-version checks reject incompatible/corrupted files before deserialization. Load only locally trained artifacts.

Dashboard controls provide **Refresh sports data**, **Train NFL model**, **Train NBA model**, and **Mark positions**. The model panels show actual backend validation reports. Missing models display an unavailable forecast with zero actionable conservative probability; no exchange-price probability fallback is used.

## Licensed current injuries and sportsbook odds

Public historical data works without provider keys. Current production roster/injury coverage and licensed odds require:

```dotenv
SPORTSDATAIO_API_KEY=
SPORTSDATAIO_PRODUCTION_ACCESS=false
ODDS_API_KEY=
```

Supply values securely through environment settings or private `.env`. Confirm your production NFL/NBA data entitlement before setting `SPORTSDATAIO_PRODUCTION_ACCESS=true`. Scrambled trial data is rejected. The SportsDataIO adapter reads schedules, team statistics, and player injury fields; The Odds API adapter reads authorized US head-to-head bookmaker odds. Missing keys make these feeds explicitly unavailable and block current-data completeness. Their live response contracts remain unverified in this environment until credential/network access is supplied; fixtures validate parsing and secret redaction.

While scanning, configured licensed feeds refresh at most every five minutes. Fresh full-roster coverage is required for both teams; insufficient coverage and unresolved injuries keep forecasts provisional. NBA preseason, spreads, totals, and props remain unmodeled; they require separately trained targets. Current injury/weather/lineup effects are not assigned invented coefficients. Advanced-stat summaries are available for research; the initial trained features use timestamped previous game results, Elo, scoring/defense, wins, rest, home advantage, and Beta strength.

Bookmaker odds are normalized and margins removed only for complete outcome sets. Comparisons require exact teams and start time; settlement equivalence remains explicitly unverified. Odds do not feed the independent model or qualify a trade.

## Scanner and paper controls

Use **Scan now** or **Start scanner**. Default series cover NFL/NBA game winners, spreads, and totals. `SCAN_SERIES=[]` includes the broader supported NFL/basketball universe. Public request rate defaults to two per second with shared Retry-After cooldowns and cancellation of outstanding requests on a failed/stopped scan. Results are paginated and cached. Inspecting a market fetches current depth and effective fee metadata.

Automatic paper orders require every gate: conservative probability >=95%, net ROI >=2%, data quality >=90/100, validated calibration, current data, executable liquidity/spread, fresh portfolio marks, complete correlation metadata, and all financial limits. Calibration success alone does not establish 95% reliability. The measured models currently have zero held-out forecasts clearing the conservative 95% gate. Missing injuries/other critical data keep current forecasts provisional. Manual paper experiments require explicit acknowledgement.

**Scan now → Resume paper trading** is the explicit recovery path after a halt. Complete marks and a cleared drawdown condition are required. Emergency stop blocks new orders and preserves holdings; it does not liquidate positions. Reconciliation reads actual market settlement outcomes for virtual positions.

## Capital, unrealized losses, and correlation

The persistent virtual account starts with `PAPER_INITIAL_CASH` (default $1,000). It never represents the user's real Kalshi balance. Existing initial cash, allocation, positions, and halts survive upgrades/restarts.

- Allocation stays at or below 70% of original cash; at least 30% remains a protected cash reserve. Profits never expand the authorized ceiling. Losses reduce usable capital.
- Defaults remain 1% cost at risk per trade and 3% per event. Contracts sharing a mapped game or the same team/ISO week also share the 3% cap, even with different Kalshi event IDs. Exposure uses gross costs without assumed hedge offsets.
- Daily risk now uses executable liquidation equity, including depth and estimated exit fees, rather than cost basis. A 5% drop from the persisted UTC-day high-water equity halts new orders. Daily total P/L includes unrealized changes.
- Liquidation walks actual held-side bids; unfillable quantities have zero liquidation value. A shared book's bid depth is consumed once across all lots. Missing or >60-second-old marks fail closed and halt trading. A scanner mark loop refreshes open holdings every 15 seconds; API orders refresh them before sizing.
- New UTC-day baselines use previous known liquidation values and current cash. Infrequent/stale observation creates an approximate boundary baseline and blocks new trading until marks recover; it is not a fabricated midnight tick.
- Transactions serialize fills, marks, settlements, and risk updates. Unique request IDs prevent duplicate spending. Position size is bounded by reserve, fixed allocation, executable liquidity, and event/correlation caps using conservative post-trade equity.

YES/NO EV, fees, capital costs, and ledger arithmetic use Decimal. HTTP financial values are strings. The NO side uses its explicit asymmetric conservative calibration bound. Paper fills account for depth, limit prices, estimated taker fees, slippage, and partial fills; unfilled remainders are canceled immediately. Queue priority, latency/market impact, and contested liquidity between paper clients are not simulated.

## Validate

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check backend scripts
.venv/bin/python -m pip check
cd frontend
npm run build
npm test
```

Playwright starts missing local services and uses system Chromium when available. Otherwise run `npx playwright install chromium` or set `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. Tests use fixtures explicitly; they never connect a live trading account.

Optional actual-data checks from repository root, with the backend running for the second command:

```bash
.venv/bin/python scripts/smoke_real.py
.venv/bin/python scripts/smoke_phase23.py
```

The first checks real books and temporary virtual fills without changing the development ledger. The second checks trained forecasts for actual upcoming schedules and an authenticated local Kalshi scan without placing any order.

## Storage and deployment status

SQLite `paper.db` is ignored. SQLAlchemy adds research, mark, correlation, and daily-equity tables without changing the Phase 1 financial rows. Initial-schema bootstrap is supported; versioned production migrations remain future work. PostgreSQL uses the installed psycopg driver and financial advisory lock path, but an actual PostgreSQL service has not been validated.

Runtime processes must restart after cloud restoration. `.env.example` describes configuration. Python dependencies are frozen in `requirements-lock.txt`; npm uses `frontend/package-lock.json`. Current sources need GitHub/raw GitHub/release assets; licensed feeds and documentation need the SportsDataIO and The Odds API domains listed in the phase report. Each cloud task is isolated: reuse the existing checkout instead of creating another Git worktree.

## Autonomous paper operation (Phase 4)

See [Phase 4 setup and deployment](docs/PHASE_4.md) for START/STOP controls, browser-independent workers, restart safety, equity performance, and the isolated real-data smoke test. Automatic trading defaults OFF after every backend restart; live execution remains disabled.
