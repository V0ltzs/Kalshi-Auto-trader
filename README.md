# Kalshi Quant AI

NFL/NBA sports research, independent calibrated win models, and safeguarded paper trading. FastAPI/Python backend; React/TypeScript/Tailwind/Recharts dashboard. **Execution stays in paper mode.** No live order, deposit, withdrawal, or real-account management implementation is present.

The authoritative requirements are [PROJECT_SPECIFICATIONS.md](docs/PROJECT_SPECIFICATIONS.md). Phase 2–3 design is in [PHASE_2_3.md](docs/PHASE_2_3.md); archived probability-tail results and historical replay are in [RESEARCH_EXECUTION.md](docs/RESEARCH_EXECUTION.md). Autonomous paper operation is in [PHASE_4.md](docs/PHASE_4.md). Current model restoration, comparisons, observation-only watchlists, data limitations and trusted reproduction commands are in [PHASE_5.md](docs/PHASE_5.md). Autonomous scheduling, shadow challengers, manual champion approval and recovery are in [PHASE_6.md](docs/PHASE_6.md). See [VALIDATION.md](docs/VALIDATION.md) for executed checks.

Current pre-deployment milestone: [readiness report](docs/FINAL_READINESS.md),
[validation](docs/VALIDATION.md), and [Oracle checklist](docs/FINAL_DEPLOYMENT_CHECKLIST.md).
All Phase 6/7 dependencies are included on `final-predeployment-readiness` for review.
Deployment and merge await owner approval; no persistent-host operation is claimed.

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

The frontend proxies `/api` to port 8000. Both development servers bind to loopback. Health is `/api/health`; API documentation is `/docs`. Production access uses the prepared SSH-only private deployment profile; any HTTPS ingress needs separately reviewed authentication and TLS. Follow the host acceptance checklist before operation.

Backend jobs start independently of the browser. **Automatic paper trading always starts OFF**, including after a crash/restart. Enter the control token and explicitly START only when all risk/data conditions permit. Existing emergency halts are never automatically cleared. Run exactly one backend process per account/database; see the [persistent service template](deploy/README.md).

Installation preserves `.env` or creates an ignored file with a random local `CONTROL_TOKEN`. Enter that token in the dashboard to authorize mutations. Tokens must have at least 24 characters. Keep the file private; never commit it or paste keys into chat. No Kalshi key is needed for public market discovery.

## Prepare sports data and models

From repository root:

```bash
.venv/bin/python scripts/research.py ingest
.venv/bin/python scripts/model_workflow.py verify
.venv/bin/python scripts/research.py status
```

Ingestion downloads published NFL schedules/results and team statistics from nflverse, and NBA schedules/results/box-score summaries from SportsDataverse. It records source URLs, retrieval times, and SHA-256 digests. The NBA archive includes regular-season/playoff games and upcoming schedules; unresolved placeholders and exhibitions are excluded. Historical final scores are replayed only after their conservatively estimated availability. No historical exchange prices or betting profits are fabricated.

Training compares independent NFL/NBA calibrated home-prior, Elo, logistic, histogram gradient boosting, XGBoost and ensemble models. Nested chronological selection, calibration, uncertainty and test seasons report accuracy, Brier, log loss and confidence coverage. Promotion requires credible paired-week improvement over the established ensemble; neither current candidate passed, so established ensembles remain active. Models never use exchange prices, sportsbook prices or upstream forecasts as features.

Model files, immutable versions, frozen inputs, held-out predictions and provenance are retained under ignored `research/`, outside Git. Back them up in trusted private storage; do not depend on an ephemeral workspace or unverified snapshot. Use `scripts/model_workflow.py export/restore/verify` with an independently retained SHA-256 and the [restore guide](docs/PHASE_5.md). Frozen-input training needs no account database. Restore trusted initial models before the first registry bootstrap; later offline training/restore does not change the database champion. Checksums/version checks reject corrupt or incompatible files but cannot make untrusted pickle safe. Phase 6 research workers train bounded challengers on a durable schedule; champion promotion always requires verified manual approval.

Dashboard controls provide **Refresh sports data**, **Train NFL model**, **Train NBA model**, and **Mark positions**. The legacy training buttons now queue challengers; they do not activate a new model. Use the AI Learning panel to inspect jobs, forward evidence, approvals and rollback. The model panels show actual backend validation reports. Missing models display an unavailable forecast with zero actionable conservative probability; no exchange-price probability fallback is used.

## Licensed current injuries and sportsbook odds

Public historical data works without provider keys. Current production roster/injury coverage and licensed odds require:

```dotenv
SPORTSDATAIO_API_KEY=
SPORTSDATAIO_PRODUCTION_ACCESS=false
ODDS_API_KEY=
```

Supply values securely through environment settings or private `.env`. Confirm your production NFL/NBA data entitlement before setting `SPORTSDATAIO_PRODUCTION_ACCESS=true`. Scrambled trial data is rejected. The SportsDataIO adapter reads schedules, team statistics, and player injury fields; The Odds API adapter reads authorized US head-to-head bookmaker odds. Missing or rejected credentials make feeds unavailable and block current-data completeness. On October 27, 2026, The Odds API sports index returned HTTP 200, but NFL/NBA odds returned `401 OUT_OF_USAGE_CREDITS`; restore legitimate quota/subscription access. SportsDataIO Teams/Players returned HTTP 200 but production entitlement remained unconfirmed; diagnostic rows were not ingested. Earlier successful licensed responses are historical validation, not proof of current access.

While scanning, configured licensed feeds refresh at most every five minutes. Fresh full-roster coverage is required for both teams; insufficient coverage and unresolved injuries keep forecasts provisional. NBA preseason, spreads, totals, and props remain unmodeled; they require separately trained targets. Current injury/weather/lineup effects are not assigned invented coefficients. Advanced-stat summaries are available for research; the initial trained features use timestamped previous game results, Elo, scoring/defense, wins, rest, home advantage, and Beta strength.

Bookmaker odds are normalized and margins removed only for complete outcome sets. Comparisons require exact teams and start time; settlement equivalence remains explicitly unverified. Odds do not feed the independent model or qualify a trade.

## Scanner and paper controls

Analysis and holding-mark workers start with the backend, even with automatic trading OFF. Use **Scan now** for immediate discovery or **Start scanner** after explicitly stopping collection. Default series cover NFL/NBA game winners, spreads, and totals. `SCAN_SERIES=[]` includes the broader supported NFL/basketball universe. Public request rate defaults to two per second with shared Retry-After cooldowns. Results are paginated and cached. Each cycle rotates a bounded number of real winner books across both leagues; unobserved/stale summaries cannot supply execution depth. Inspecting a market fetches current depth and effective fee metadata.

Automatic paper orders require every gate: conservative probability >=95%, net ROI >=2%, data quality >=90/100, validated calibration, current data, executable liquidity/spread, fresh portfolio marks, complete correlation metadata, and all financial limits. Calibration success alone does not establish 95% reliability. The measured models currently have zero held-out forecasts clearing the conservative 95% gate. Missing injuries/other critical data keep current forecasts provisional. Manual paper experiments require explicit acknowledgement.

The dashboard ON/OFF switch authorizes automatic PAPER orders. OFF revokes authority and cancels pending bot requests under the financial lock, including requests awaiting a second book. Holdings remain open. Existing authenticated manual paper experiments remain separate from the bot switch. **Emergency STOP blocks all new paper orders**, cancels pending requests, and preserves holdings. Source/worker failures revoke automatic authority; database outages also revoke it in memory before a failed persistence attempt.

**Scan now → Resume paper trading / Reset paper halt → explicit START** is the recovery path after a halt. Fresh complete marks and a cleared drawdown condition are required. Resetting a halt does not enable the bot. Reconciliation verifies finalized exchange dollar payouts, original event identity and recorded rules. Comparable verified final sports scores append model outcomes; conflicts halt paper trading. Predictions and trade forecasts are never rewritten.

## Capital, unrealized losses, and correlation

The persistent virtual account starts with `PAPER_INITIAL_CASH` (default $1,000). It never represents the user's real Kalshi balance. Existing initial cash, allocation, positions, and halts survive upgrades/restarts.

- Allocation stays at or below 70% of original cash; at least 30% remains a protected cash reserve. Profits never expand the authorized ceiling. Losses reduce usable capital.
- Defaults remain 1% cost at risk per trade and 3% per event. Contracts sharing a mapped game or the same team/ISO week also share the 3% cap, even with different Kalshi event IDs. Exposure uses gross costs without assumed hedge offsets.
- Daily risk now uses executable liquidation equity, including depth and estimated exit fees, rather than cost basis. A 5% drop from the persisted UTC-day high-water equity halts new orders. Daily total P/L includes unrealized changes.
- Liquidation walks actual held-side bids; unfillable quantities have zero liquidation value. A shared book's bid depth is consumed once across all lots. Missing or >60-second-old marks fail closed and halt trading. A scanner mark loop refreshes open holdings every 15 seconds; API orders refresh them before sizing.
- New UTC-day baselines use previous known liquidation values and current cash. Infrequent/stale observation creates an approximate boundary baseline and blocks new trading until marks recover; it is not a fabricated midnight tick.
- Transactions serialize fills, marks, settlements, and risk updates. Unique request IDs prevent duplicate spending. Position size is bounded by reserve, fixed allocation, executable liquidity, and event/correlation caps using conservative post-trade equity.

YES/NO EV, fees, capital costs, and ledger arithmetic use Decimal. HTTP financial values are strings. The NO side uses its independent opponent-win estimate and asymmetric conservative bound, excluding ties as full wins. Paper requests wait configurable simulated latency (default 250 ms), fetch a second executable book, and recheck all gates against actual depth, limit prices, per-level estimated fees and aggregate net ROI. Partial fills are possible; unfilled remainders are cancelled. A displayed observation's depth cannot be consumed twice locally. Queue priority, hidden liquidity, real latency/market impact, and competition from other clients remain unmodeled. The reviewed public fee PDF is rechecked hourly; changes require manual review.

The performance panel reports actual virtual balances, allocation/reserve, realized/unrealized P&L, fees, settled-cost ROI, observed maximum drawdown and 24h/7d/30d/all charts. Weekly/monthly equity changes display **Unavailable** without a complete boundary observation; empty settled samples do not display invented win rates. The initial-cash baseline and Decimal ratios prevent lost precision in maximum drawdown. Charts preserve actual recorded extrema, not unobserved historical paths.

## Validate

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check backend scripts
.venv/bin/python -m pip check
cd frontend
npm run build
npx prettier --check src tests
npm test
```

Playwright starts missing local services and uses system Chromium when available. Otherwise run `npx playwright install chromium` or set `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. Tests use fixtures explicitly; they never connect a live trading account. When the retained ledger must remain untouched, set `DATABASE_URL` and `RESEARCH_DIRECTORY` to separate test paths before `npm test`; Playwright-owned backends inherit those paths.

Optional actual-data checks from repository root, with the backend running for the second command:

```bash
.venv/bin/python scripts/smoke_real.py
.venv/bin/python scripts/smoke_phase23.py
.venv/bin/python scripts/smoke_phase4.py --seconds 90 --output research/phase4-smoke.json
```

The first checks real books and temporary virtual fills without changing the development ledger. The second checks trained forecasts for actual upcoming schedules and an authenticated local Kalshi scan without placing any order.

The Phase 4 check runs its own backend lifespan without a browser, uses a temporary database/token, copies only actual sports observations and any available local models, and tests real read-only NFL/NBA scanning, heartbeat, START/STOP, recording, safe shutdown and restart-OFF. It checks that retained cash, reserve, allocation, trade count and halt remain unchanged. It neither resets the development account nor forces a qualifying trade. The short dwell is not a 24/7 uptime or profitability test.

## Storage and deployment status

SQLite `paper.db` is ignored. SQLAlchemy adds research, mark, correlation, daily-equity, worker-authority, order-attempt, trade-context, performance, quote-history and outcome tables without changing the Phase 1 financial schema. Initial-schema bootstrap is supported; versioned production migrations remain future work. PostgreSQL uses the installed psycopg driver and financial advisory lock path, but an actual PostgreSQL service has not been validated. Growing archives need disk monitoring and consistent backups; no automated deletion is configured.

Runtime processes must restart after cloud restoration. `.env.example` describes configuration. Python dependencies are frozen in `requirements-lock.txt`; npm uses `frontend/package-lock.json`. Current sources need GitHub/raw GitHub/release assets; licensed feeds and documentation need the SportsDataIO and The Odds API domains listed in the phase report. Each cloud task is isolated: reuse the existing checkout instead of creating another Git worktree.

Phase 5 research adds an observation-only 85/90/95% central-probability watchlist and 7/14/30-day coverage summaries. These filters cannot lower automatic trading gates. Run `scripts/audit_providers.py`, use the trusted `scripts/model_workflow.py` workflow, and see [Phase 5](docs/PHASE_5.md) for execution sensitivity and isolated smoke commands. Current held-out conservative-95% qualifiers and observed smoke ROI qualifiers are zero; historical executable profitability remains unmeasurable.

## Autonomous learning and champion governance

Research runs without the browser and independently of paper START/STOP. Its initial default is ON, with persisted pause/resume, daily reporting, weekly eligibility review, meaningful-new-game thresholds, bounded jobs/retries and four fixed challenger configurations. No challenger automatically replaces a champion. Approval needs authenticated review of sufficient untouched paired forward evidence; rollback is atomic and restricted to verified prior champions. Research never clears the emergency halt or grants paper authority.

The database champion registry is authoritative after initialization. Legacy filesystem model aliases and offline `model_workflow.py verify` are not proof of the currently deployed champion. Use `GET /api/learning`; back up both the database and complete research directory on private persistent storage. Standalone offline training tools remain available for explicit reproduction, while production APIs queue challengers.

The final bounded validation trained four NBA challengers and recorded four shadow snapshots on one shared game. It found no newly finalized games relative to the champion baseline, so the live-source window used an explicit queue request; automatic scheduling is tested separately. No model was promoted, no verified improvement found and no paper trade forced. The four retrospective scores use different windows from the retained champions and do not establish improvement or profit. See [Phase 6 evidence](docs/VALIDATION.md), unresolved quota/injury limits and [deployment instructions](deploy/README.md).

Phase 7 adds [production preparation and prospective validation](docs/PHASE_7.md), an Operations dashboard, PostgreSQL migrations, immutable forward predictions, separate training pause, supervised recovery and [verified backup/restore](docs/BACKUP_RESTORE.md). See [current validation](docs/VALIDATION.md) for executed results and deployment/provider blockers. Paper remains OFF on restart, emergency halts persist, and champion promotion remains manual.

Oracle Always Free ARM64 deployment preparation: [operator guide](docs/ORACLE_ARM64.md)
and [validation evidence / unverified host checks](docs/ORACLE_ARM64_VALIDATION.md).
