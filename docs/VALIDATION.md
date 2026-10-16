# Current validation: probability and execution evidence

Executed in the cloud development machine on 2026-10-13. Earlier Phase 2–3 validation is recorded in [PHASE_2_3.md](PHASE_2_3.md); current results and limitations are in [RESEARCH_EXECUTION.md](RESEARCH_EXECUTION.md).

| Check | Outcome |
| --- | --- |
| `./scripts/install.sh` with frozen dependencies | Passed; private `.env` preserved, explicit SciPy dependency already pinned |
| `python -m pytest -q` | 120 passed; one upstream Starlette/httpx deprecation warning |
| `ruff check backend scripts` and `git diff --check` | Passed |
| `python -m pip check` | Passed; no broken requirements |
| Frontend `npm run build` | Passed: TypeScript and production bundles |
| Frontend `npm test` | Two Chromium tests passed against the actual local backend, including tail counts and unavailable win rates |
| Public NFL/NBA ingestion | Passed: 7,548 NFL and 20,350 NBA games; 32 NFL and 30 NBA team-stat summaries |
| Independent walk-forward training | Passed: three folds per league, 855 NFL and 3,944 NBA held-out games, checksummed prediction/model artifacts |
| Licensed The Odds API | Passed: 125 NFL and 134 NBA quotes; 14 NFL and 11 NBA matched scheduled events with sufficient fresh consensus |
| Real Kalshi matching/book checks | Passed: 969 scanned markets, 687 schedule matches, 58 verified winner-rule contracts; inspected actual NFL/NBA complementary quotes |
| Historical NFL quotes | Passed: 1,430 actual one-minute candles, finalized $0 YES payout, applicable October fee-change evidence |
| Historical NBA quotes | Passed: 1,440 archived candles and finalized $0 YES payout; June historical fees remain unavailable |
| Actual recorded-book archive/export/replay | Passed: two real book/prediction records checked; zero qualifying fills, return remains null |
| Temporary virtual-book smoke | Passed: real NFL/NBA books, conservative schedule costs, partial paper fills, reserve, duplicate/restart behavior; scratch ledger only |
| API/model/scanner smoke | Passed: independent NFL/NBA forecasts, actual scan, zero automatic paper trades, live disabled |
| Production SportsDataIO | Blocked: key present, production entitlement flag remains false; no injury/stat requests made |
| PostgreSQL service | Unrun: no service configured |
| Real Kalshi account / live execution | Unrun: intentionally absent |
| New hosted GitHub Actions run | Not established by local checks; the existing workflow runs the expanded suite on push |

The added tests exercise exact tail intervals and empty bins, one prediction per game, week clustering, missing/future data, recorded-evidence integrity, latency price changes, missing depth, stale quotes, fee-effective windows/overrides, partial/fair-price settlements, contradictory/future settlement evidence, gross YES/NO sibling exposure, shared book depth, and unrealized replay drawdown. All original tests were retained. Test datasets and simulated returns are explicitly fixtures; actual provider checks and historical reports use real response data.

Initial lint findings and a fixture Decimal serialization warning were corrected. No required test remains failed or skipped. The upstream deprecation and npm color/cache/update notices are nonfatal and remain visible. SportsDataIO's entitlement block and missing execution evidence are coverage limitations, not passing production integrations.

No performance/profitability claim is supported: NFL has zero calibrated predictions at or above 90%; pooled NBA has 33 such games and 28 wins, with a central 95% interval of 68.10–94.89%. Both leagues have zero predictions passing the conservative 95% gate. OHLC candles lack displayed depth; historical release times are imputed; exact paid fees and complete point-in-time forecast/feature coverage are unavailable.

Reports committed for review: [model/tail evaluation](reports/high_probability_models.json), [current provider and contract checks](reports/data_integrations.json), [actual historical quote coverage](reports/historical_quote_coverage.json), and [strict recorded-book replay](reports/recorded_book_replay.json). Raw payloads, source archives, trained binaries, and private credentials remain ignored. All risk limits and paper-only execution remain in effect.

The development account's earlier emergency stop at 16:49 UTC remains set. Its cash is $1,000, allocation $700, and protected reserve $300. Existing halts were preserved while scans, model evaluation, and isolated replay remained available. Updated cloud startup instructions were saved as a reviewable draft; publication and fresh-task restoration were not asserted.


## Phase 4 rebuild validation (2026-10-16)

Remote main was checked through GitHub and Git transport at
`54c5b7c8cffa1dd45c788730e3834eaa263525b1`. The supplied checkout was clean.
A separate clone uses `phase4-rebuild`; no inaccessible workspace was reset or
removed. Frozen dependencies were restored in the new clone (the restored initial
venv lacked XGBoost/PyArrow/NCCL). The unchanged 120-test suite then passed.

The new continuous real-data smoke passed without an open browser: 110 actual
NFL/NBA contracts in its first scan, six executable book records, one clearly
injected temporary failure followed by a real successful retry, zero paper
trades, STOP without new orders, and restart OFF with the isolated halt retained.
The existing development account was opened read-only before/after: halt true,
$1,000 cash, $300 reserve unchanged. See
[actual smoke report](reports/phase4_continuous_smoke.json). No licensed sports
provider/model readiness or qualifying fill was claimed by this smoke.

The added safety tests cover authenticated START/STOP, STOP/restart/emergency
during preparation, replaced owners, stale heartbeats, duplicate requests,
concurrent ticker exposure, final stale/price/fee/probability checks, partial
quantity fees, retries without a browser, halt revocation, precise Decimal
maximum drawdown, missing marks/history, outage gaps, actual filled-cost ROI,
append-only snapshots, and both contract sides. All original 120 tests remain.
Existing fee document/effective-window and settlement-conflict tests are retained.

See [Phase 4 operations](PHASE_4.md) for single-process deployment, explicit
manual experiment semantics, history requirements, and remaining limitations.
No live orders, credentials, deposits, transfers, or live execution code were
introduced. A short smoke cannot prove long-duration uptime or profitability.

Final local checks for the rebuilt branch:

| Check | Result |
| --- | --- |
| Complete backend suite | 151 passed (all original 120 retained); one upstream Starlette/httpx deprecation warning |
| Chromium browser suite | 3 passed against isolated `work/browser.db` |
| Frontend TypeScript + production build | Passed |
| Backend Ruff and whitespace checks | Passed |
| Python `pip check` | Passed; no broken requirements |
| Frontend `npm ls --depth=0` | Passed |
| Frontend `npm audit --audit-level=high` | Passed; 0 vulnerabilities across the installed dependency graph |
| Real Kalshi continuous-operation smoke | Passed; details and limits above |

The initial frontend dependency audit identified inherited Tailwind 3 development
transitive advisories (braces and postcss-selector-parser). Tailwind and its
PostCSS integration were migrated to 4.3.3, removing that dependency path; both
production build and all browser checks passed again. Runtime-only audit also
reported zero vulnerabilities. Equity chart gap preservation was reduced to a
single traversal so week-long histories do not multiply chart processing work.
Hosted GitHub Actions validates pushed commits independently; its status must
be checked for the PR head before any merge. No merge is performed here.

Final review also verifies that STOP and emergency requests reaching a replaced backend still revoke the currently active owner. A replaced backend cannot START. Two additional regression tests cover these global stop semantics.
