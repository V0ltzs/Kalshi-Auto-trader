# Phase 1 validation

Executed in the cloud development environment on 2026-10-13:

| Check | Result |
| --- | --- |
| `./scripts/install.sh` repeated with frozen dependencies | Passed; existing local configuration preserved |
| `python -m pytest -q` | 37 tests passed; one upstream Starlette/httpx deprecation warning |
| `ruff check backend scripts` | Passed |
| `python -m pip check` | Passed; no broken requirements |
| Frontend `npm run build` | Passed; TypeScript checked and production bundles generated |
| Frontend `npm test` | 1 Chromium Playwright test passed against the running local backend |
| Runtime health, portfolio reserve, paginated market endpoints | Passed; actual core NFL/NBA refresh returned 969 markets with zero automatic trades |
| Official OpenAPI schema download | Passed |
| HTTP 429 recovery and long Retry-After rejection | Covered by automated tests, including cancellation of other requests on failed scans; default request rate reduced to 2/second |
| Actual full Kalshi sports scan | 17,798 markets returned in approximately 156 seconds |
| `scripts/smoke_real.py` | Real NFL/NBA book retrieval, temporary paper fills, fees, reserve, restart replay passed |
| Official fee schedule PDF retrieval | Blocked by egress proxy; quadratic fees remain estimates |
| PostgreSQL service integration | Not run; no PostgreSQL service configured |
| Independent trained-model calibration/backtesting | Not run; no historical dataset/model available |
| Authenticated Kalshi account/live execution | Not run; intentionally absent in Phase 1 |
| Hosted GitHub Actions | Workflow added; execution not claimed by these local checks |

Financial tests include 100 concurrent attempted orders against a shared SQLite ledger and eight concurrent replays of the same order ID. They verify that total committed cost stays within the 70% allocation and cash stays above the 30% reserve, and that replaying a request records only one trade.

Real-data smoke fills use temporary virtual accounts that are deleted after the check. Unit-test API responses and validated-model forecasts are explicitly fixtures; they do not provide evidence of model accuracy or profitability.
