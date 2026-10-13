# Current validation: Phases 2–3

Executed in the cloud development machine on 2026-10-13:

| Check | Outcome |
| --- | --- |
| `./scripts/install.sh` repeated with updated frozen dependencies | Passed; private `.env` preserved |
| `python -m pytest -q` | 60 passed; one upstream Starlette/httpx warning |
| `ruff check backend scripts` | Passed |
| `python -m pip check` | Passed |
| Frontend `npm run build` | Passed: TypeScript and production bundles |
| Frontend `npm test` | Two Chromium tests passed against the actual local backend |
| Public NFL/NBA ingestion | 7,548 NFL and 20,350 NBA game records; 32 NFL and 30 NBA team-stat summaries |
| Independent league training | Three chronological folds per league; separate fit/calibration/uncertainty/test partitions |
| Actual scheduled-game model forecasts | NFL and NBA independent probabilities returned; provisional due to missing current critical data |
| Authenticated local Kalshi refresh | 969 markets; 56 independent NFL rows in an inspected page; zero automatic paper trades |
| Real order book/temporary paper smoke | NFL/NBA depth, estimated fees, protected reserve, and restart replay passed |
| Production SportsDataIO/The Odds API | Not run: credentials absent; current provider domains blocked by proxy |
| PostgreSQL service | Not run: no service configured |
| Real Kalshi account / live execution | Not run: intentionally absent |
| Hosted GitHub Actions | Workflow retained; local validation does not establish hosted CI status |

Tests include 100 attempted concurrent allocation orders and a separate shared team/week cap across 20 concurrent correlated attempts. Duplicate replays, existing positions, asymmetric YES/NO bounds, future results, independent price inputs, corrupted model files, incomplete rosters, trial feeds, secret redaction, liquidation slippage/depth, unrealized daily loss, stale marks, midnight rollover, and restart halts are covered.

Test-model datasets/API responses are explicitly synthetic fixtures. Production evaluation uses actual published historical results. No historical trading profit, current injury coverage, sportsbook connection, or 95%-win reliability is fabricated. See [PHASE_2_3.md](PHASE_2_3.md) for model numbers and exact limitations.
