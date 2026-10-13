# Kalshi Quant AI

Phase 1 sports-market research and paper trading, with a FastAPI backend and a React/TypeScript/Tailwind dashboard. **Live trading is unavailable.** This code has no authenticated order-submission, deposit, withdrawal, or account-management API.

The authoritative requirements are in [docs/PROJECT_SPECIFICATIONS.md](docs/PROJECT_SPECIFICATIONS.md). Read [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for verified capabilities and remaining phases.

## Start locally

Requires Python 3.12+, Node 22+, and npm. On Linux/macOS:

```bash
./scripts/install.sh
./scripts/start_backend.sh
```

In another terminal, from this repository:

```bash
cd frontend
npm run dev
```

The frontend proxies `/api` to the backend on port 8000. Both development servers bind to loopback. The API health endpoint is `/api/health`; API documentation is `/docs`. Do not expose these development servers publicly; production deployment requires HTTPS, user authentication, and deployment hardening.

The install script preserves an existing `.env`. Otherwise it creates an ignored `.env` with a random local `CONTROL_TOKEN`. Enter that token from your local configuration in the dashboard to authorize controls. Never commit the file or share its token. All mutations require a token of at least 24 characters. Read-only local research endpoints are unauthenticated. No Kalshi credentials are required for public market discovery.

Start the scanner using **Start scanner** or **Scan now**. Default discovery prioritizes NFL/NBA game winners, spreads, and totals. Set `SCAN_SERIES=[]` to include all supported NFL/basketball series, including player/season markets; a broad scan can take several minutes. `KALSHI_REQUESTS_PER_SECOND` defaults to 2, with shared Retry-After/backoff handling to avoid request bursts. The dashboard polls every five seconds and paginates results. Inspect a market to fetch current order book depth and effective fee metadata. Stale snapshots are rejected for trading; each paper order fetches current executable depth again.

All estimates are **provisional market midpoints**, not independent trained sports predictions. The 15 percentage-point haircut is a heuristic, not a statistically validated confidence bound. No markets qualify for automatic execution in Phase 1. Manual paper experiments require explicit acknowledgement. If no contracts meet the strategy, the automatic paper engine executes zero trades.

## Capital and paper fills

The virtual account begins with `PAPER_INITIAL_CASH` (default $1,000). This is a simulated balance, never your real Kalshi balance. Its initial balance and allocation persist in SQLite across restarts. Changing the environment variable does not reset an existing session.

- At most 70% of the original cash is allocated; at least 30% stays protected.
- Defaults: 1% cost at risk per trade, 3% exposure per event, and a 5% **realized** daily loss halt.
- Dashboard risk controls can tighten these ceilings. Increasing a previously reduced allocation needs a separate explicit checkbox and cannot exceed 70% of original cash.
- Remaining buying power accounts for open acquisition costs including fees, fixed allocation, losses, and reserve. Profits never expand the original allocation ceiling.
- Database transactions serialize fills and settlements. Request IDs prevent replayed orders from spending twice; reused IDs with different payloads are rejected.
- Fills walk executable order book levels up to the limit price, quantity, depth, and all risk ceilings. Fractional depth is rounded down to whole contracts. Fees round up per consumed price level, giving a conservative fill estimate.
- A critical scan/data failure or emergency stop blocks new trades without liquidating positions. Resume requires a successful fresh scan and a cleared daily loss condition.
- **Reconcile settlements** reads actual Kalshi results for paper positions; it does not invent outcomes.

For a contract paying $1, `EV = conservative probability - acquisition price - fee per contract`. Net ROI divides expected profit by total cost including fees. Both YES and NO are supported, with NO probability derived from the calibrated complement when available.

## Test and build

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check backend scripts
.venv/bin/python -m pip check
cd frontend
npm run build
npm test
```

Playwright starts the backend/frontend if they are not already running. It uses system Chromium when available. Otherwise install the browser with `npx playwright install chromium` or set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to an installed Chromium executable. Browser tests exercise the real local backend; unit tests use clearly identified API fixtures and no real-money operations.

Optional, network-dependent checks:

```bash
.venv/bin/python scripts/smoke_real.py
```

This retrieves live NFL/NBA data and tests virtual fills in temporary databases, then deletes them. It never submits a real order or changes your development portfolio. Market availability varies; the script reports an empty league without fabricating data.

## Configuration and storage

See `.env.example`. The SQLite development database is `paper.db` (ignored). Financial arithmetic uses Decimal and HTTP financial values are serialized as strings. UTC timestamps are used internally. The database stores initial allocation, positions, fills, forecasts, realized P/L, and audit entries. Current market discovery cache is in memory; scanner processes must be restarted after environment restoration.

For PostgreSQL use `DATABASE_URL=postgresql+psycopg://...` supplied securely. The driver and PostgreSQL transaction-lock path are implemented; an actual PostgreSQL service has not yet been validated. Phase 1 creates the initial schema through SQLAlchemy. Versioned production migrations, multi-user isolation, and production deployment are later work; never use this development ledger to manage a real account.

Required public network destinations: `api.elections.kalshi.com` for data and `docs.kalshi.com` for official documentation. Dependency setup needs PyPI and npm registries. The official fee schedule is linked at `https://kalshi.com/docs/kalshi-fee-schedule.pdf`. The taker calculation currently implements the standard quadratic formula `ceil_cent(0.07 × multiplier × contracts × price × (1 − price))`. Effective series/event fee type and multiplier are fetched before paper fills; unsupported fee schedules fail closed. Fees are estimates, with no live execution readiness claim.

## Repository layout

```text
backend/app/        API, scanner, probability utilities, strategy, Decimal math, database, ledger
backend/tests/      Financial, risk, concurrency, recovery, API, and adapter tests
frontend/src/       Responsive dark-mode dashboard
frontend/tests/     Playwright browser tests
scripts/            Repeatable install, backend startup, and opt-in real-data smoke check
docs/               Full specifications, evidence, and phased roadmap
```

The frozen Python dependency set is `requirements-lock.txt`; `pyproject.toml` declares direct dependencies and `requirements.txt` supports the usual editable development install. The frontend has a committed npm lockfile; use `npm ci`. Cloud tasks are already isolated: use the existing checkout rather than creating another Git worktree.
