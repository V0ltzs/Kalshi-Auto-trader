# Current validation: autonomous paper trading

Executed October 27, 2026 (America/New_York) in the managed development machine.
Phase 1–3 code and tests were retained. Earlier results are preserved in
[October 13 validation](VALIDATION_2026-10-13.md),
[Phase 2–3](PHASE_2_3.md) and [research execution](RESEARCH_EXECUTION.md).
The current design and limits are in [PHASE_4.md](PHASE_4.md).

| Check | Result |
| --- | --- |
| Complete backend suite | **167 passed**, zero failed/skipped; all 120 original tests retained |
| Python lint: `ruff check backend scripts` | Passed |
| Dependency consistency: `python -m pip check` | Passed |
| Frontend `npm run build` | Passed: TypeScript and production bundles, 617 modules |
| Frontend formatting: `npx prettier --check src tests` | Passed; Playwright configuration also checked |
| Chromium browser suite | **5 passed**, zero skipped; running-worker and test-owned backend runs |
| Actual isolated continuous test | **91.2 seconds**, three completed cycles, six NFL/NBA books, two equity observations |
| Actual fee/rules evidence | Six winner-rule matches; fee PDF SHA-256 matched reviewed document |
| START/STOP, heartbeat, shutdown, restart | Passed; restarted bot OFF, no pending requests |
| Retained account | Unchanged: halted, cash $1,000, allocation $700, reserve $300, zero trades |
| Public sports ingestion | 7,548 NFL / 20,350 NBA games, 32 NFL / 30 NBA team-stat summaries |
| Licensed odds | Unavailable: actual The Odds API requests returned HTTP 401 with configured binding |
| SportsDataIO production | Unavailable: entitlement unconfirmed; no fabricated injury data |
| Trained runtime artifacts | Absent in restored filesystem; no automatic replacement training |
| Persistent service template | Syntax passed with local path/user substitutions; service not installed |
| Master specification | Unchanged; SHA-256 `f6f363117d83e07cb2cf730e63072fea219e34b5f2c44e85c6be743214ed311f` |
| PostgreSQL / dedicated deployment / 24-hour uptime / disk-full load | Unrun |
| Real-money trading | Unavailable by design; no live orders or real-account calls |
| Hosted GitHub Actions | Not established by local checks; workflow runs on push |

The 47 added/expanded backend cases cover default-OFF and retained halts,
lease ownership/expiry, duplicate and concurrent order requests, STOP while a
request awaits a quote, emergency STOP during latency, manual and bot blocking
through database outages, realistic second-book price changes, partial fills,
per-level fees, aggregate net-ROI rechecking, single-use displayed depth,
independent probability/data/rules/correlation gates, background qualifying
fixture execution, fair NFL/NBA recording, missing period boundaries, exact
maximum drawdown, realized cost-basis returns, fee-PDF cache/changes/failures,
worker retry/redaction, authentication, legacy archive compatibility, immutable
forecasts, settlement-rule/event/payout conflicts, ties/fair-price cancellations,
and verification against final sports scores. All existing correlation,
unrealized drawdown, model, data-integration and historical replay tests remain.

Initial test collection failed because the restored environment lacked locked
XGBoost dependencies. Installation from the existing lockfile repaired it.
New-test imports for `select` and `BotState` initially failed and were corrected;
no assertion or safeguard was removed. The final suite has no unresolved failures.
One upstream Starlette/httpx TestClient deprecation warning remains; pip cache
and npm color/update notices are nonfatal.

The real-data smoke runs an isolated temporary paper account and backend lifespan
without a browser. It copies only actual sports observations and any available
models, uses read-only Kalshi GETs, generates no sample markets or injuries, and
checks the retained account before and after. Synthetic qualifying trades used
by unit tests are never reported as economic evidence. Browser mutation tests
intercept requests; Playwright-owned servers disable external collection only
to keep UI checks deterministic. Actual worker operation has separate evidence.

The final real-data run placed **zero paper trades** and reported zero simulated
profit. Missing model artifacts, unavailable injuries, and rejected licensed
credentials prevent strategy readiness. No profitable or reliable 95% strategy
is established by this run. Earlier high-probability/model/replay reports remain
historical; their fee/depth/availability limitations still apply. Long-term uptime,
actual execution quality and credible out-of-sample returns after costs remain
unproven.

Reusable cloud startup instructions were saved in the environment draft. Only
`start_skill` changed; installation instructions, network policy and credential
requirements were preserved. Review/save in environment settings and publish
to retain the new startup guidance. Publication and restoration into a fresh
task have not been verified.

Committed evidence: [continuous operation](reports/phase4_continuous.json),
[validation summary](reports/phase4_validation.json),
[earlier probability-tail evaluation](reports/high_probability_models.json),
[earlier provider checks](reports/data_integrations.json),
[historical quote coverage](reports/historical_quote_coverage.json), and
[recorded-book replay](reports/recorded_book_replay.json).
