# Validation — Phase 6, October 28, 2026 (UTC)

Phase 5 was verified merged in main `d5c6eb516c6c4bd4ce9977e43c32c8903f9c827d`
(PR #2) before work began on `phase6-autonomous-learning`. Baseline validation
passed 219 backend and seven browser tests, and trusted model restoration passed.
The [Phase 5 report](VALIDATION_PHASE5.md) is preserved. All prior tests remain;
main is not merged automatically.

| Check | Executed result |
| --- | --- |
| Complete backend suite | **270 passed**, zero failed/skipped; original 219 retained |
| Chromium browser tests | **10 passed**, zero failed/skipped; isolated DB/restored champions |
| Production frontend build | TypeScript/Vite passed; 619 modules |
| Ruff lint / formatting | Passed; 82 Python files already formatted |
| Frontend formatting | Prettier passed for src, tests and Playwright configuration |
| Dependency consistency | `pip check` passed; existing dependency lockfiles unchanged |
| Champion restoration | Trusted Phase 5 bundle verified before implementation and in actual smoke |
| Training reproducibility | All four actual NBA candidates repeat-fit exact final holdout probabilities |
| Actual read-only data / paper smoke | **96.0 seconds**, three NFL/NBA scan cycles, six genuine book snapshots |
| Genuine newly completed games in that window | **0 NFL / 0 NBA** relative to the champion's frozen input IDs |
| Automatic new-data retraining | Passed controlled scheduler tests; **not exercised by new real results in the smoke** |
| Actual challenger training | One explicit manual queue request after collection/review; four NBA configurations |
| Actual shadow predictions | Four model rows on **one shared canonical game**, no resolved forward comparison |
| Manual approval / rollback | Authenticated, atomic, fenced operations passed controlled synthetic tests; no actual promotion performed |
| New verified improvements | **0**; no automatic promotion and no profitability claim |
| Independent paper operation | Scanner/recorder/heartbeat continued while research ran; isolated bot OFF/halted, zero trades |
| Restart recovery | Actual models/jobs/shadows/OFF authority/halt retained; controlled interruption/retry tests pass |
| Full isolated research restore | Fresh directory and Python process: six models, one completed job, four shadow rows, OFF/halt preserved |
| Retained financial records | All account/trade/risk rows equal the pre-Phase-6 backup |
| Public NFL/NBA integrations | Current stats and historical results available in actual requests |
| Licensed providers | Odds quota exhausted; SportsDataIO production injury entitlement unconfirmed |
| Historical executable profitability | Unmeasurable; no fabricated depth, probabilities or settlements |
| Live trading | Disabled; no real account/order/deposit/withdrawal implementation or live credentials added |
| GitHub PR creation | Attempt failed: `Post "https://api.github.com/graphql": Forbidden`; branch push works |
| Hosted CI / separate cloud restore / PostgreSQL / host disk-full / multiweek operation | Not verified in this task |

## Safety and unchanged records

Limits remain 95% minimum conservative probability, 2% minimum net expected ROI,
70% maximum original-cash allocation, 30% protected reserve, 1% per trade,
3% event/game/team-week correlated exposure and 5% daily high-water drawdown.
No model result changes a threshold. Research never authorizes a fill or clears
an emergency halt. Paper always boots OFF. In-flight execution now also checks
the current champion version/generation under the financial transaction.

Original cash is $1,000, allocation $700, reserve $300, halt set and trade count
zero. Raw account/trade/risk-row SHA-256 remains
`489734dd3c026511d85673d4333c1c704ae3e6d354706ff9638ec7c0ee2f87a5`.
The smoke's SQLAlchemy-typed representation uses a different fingerprint algorithm;
its `6c22899e…3445c4d` before/after values also match. The unchanged master
specification SHA-256 is
`f6f363117d83e07cb2cf730e63072fea219e34b5f2c44e85c6be743214ed311f`.
Browser/smoke accounts are isolated. No original financial row or halt was reset.

New tests cover immutable availability/versioning, conflicting and incomplete
finals, stale/ISO provider timestamps, semantic dataset identity, source cutoff
leakage, scheduled eligibility, duplicate/fenced jobs, training interruption and
bounded retry/backoff/timeout, DB transaction failure, corrupt/missing artifacts,
code changes, all promotion checks, unauthorized and concurrent decisions,
verified/failed rollback, prospective shadows, settlement conflicts and champion
replacement during execution. Existing risk, fee, STOP/in-flight, correlation,
unrealized loss, maximum-drawdown rounding and insufficient weekly/monthly-history
tests remain passing. Synthetic approval/rejection fixtures are explicitly test
scenarios; they are not evidence of a real qualified model.

## Models, calibration and uncertainty

| Retained champion | Version | Games | Accuracy | Brier | Log loss |
| --- | --- | ---: | ---: | ---: | ---: |
| NFL | `nfl-sports-results-v3-20261027T181502-bb2d7e8b27-3eb62c07` | 855 | 63.45% | 0.225225 | 0.641778 |
| NBA | `nba-sports-results-v3-20261027T181506-4b018d30e8-805fa526` | 3,944 | 65.99% | 0.211824 | 0.611658 |

Both general models remain unchanged at generation 1. Conservative-95% held-out
qualifiers remain zero. Central-probability 85/90/95% counts remain NFL 1/0/0 and
NBA 156/33/0; NBA's 90–95% bin won 28/33. Sparse historical bins do not establish
95% reliability. Original ensembles were reproduced from results in Phase 5,
rather than recovering unavailable original binaries.

| New NBA configuration | Historical games | Accuracy | Brier | Log loss | ECE |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logistic regression | 2,400 | 67.17% | 0.209254 | 0.606348 | 0.009640 |
| Histogram gradient boosting | 2,400 | 67.04% | 0.210453 | 0.608995 | 0.005553 |
| XGBoost | 2,400 | 67.21% | 0.210231 | 0.608613 | 0.005799 |
| Ensemble | 2,400 | 66.94% | 0.210147 | 0.608206 | 0.005889 |

These are four configurations on the same historical cohort, with different
windows from the champion's 3,944-game report. They **do not establish improvement**.
Retrospective source-release times are imputed, not verified historical receipt;
reused historical windows are diagnostic, not untouched validation. Complete
probability bands, calibration/reliability bins, confidence intervals, season/team
stability and exploratory pattern statistics are in the challenger report/API.
No missing injury, lineup, QB, weather, advanced-stat or market-depth input is invented.

Forward promotion requires a fixed earliest common pregame sample of at least
100 games/ten week clusters, verified comparable sports and exchange outcomes,
paired improvement with uncertainty, acceptable calibration, no critical
regression and all integrity/runtime/safety checks, followed by manual approval.
Experiment-index alpha spending and week bootstrap reduce repeated-testing risks;
team dependence, finite bootstrap resolution and empirical error-control limits
remain documented. Four current shadow rows share **one game**, not four samples.
There are no resolved paired outcomes or actual recommendations/promotions yet.

## Actual run, resolved failures and limitations

The final genuine-data run trained the four NBA candidates from authorized public
results, checked reproducibility/paper-safety tests, recorded actual Kalshi prices
and restarted without losing research state. The research poll/report/review
intervals and new-game thresholds were accelerated only inside the isolated test;
paper thresholds and prospective approval floors stayed unchanged. The source had
no new final IDs relative to champion inputs, so after real collection and an
eligibility review the harness explicitly queued one experiment. Do not describe
that as a real new-game-triggered automatic retraining event. Scheduled triggering
and new-result ingestion are verified using labeled controlled fixtures.

Two initial actual checks failed and are retained: a 300-second timeout traced
to an ISO timestamp passed into a datetime-only freshness helper; a second harness
attempt requested training before both league checkpoints were ready. The helper
and harness ordering were fixed, and regression tests and subsequent actual runs
passed. Initial new fixture/format issues were also corrected without removing
tests or weakening safeguards. Final suites have no unresolved failures. One
upstream Starlette/httpx deprecation warning and nonfatal pip-cache/npm notices remain.

The Odds API returned 401/quota exhausted; production injury access is not
confirmed. Public schedules, scores and summaries work. Restore legitimate quota
and production entitlements; never ingest scrambled trial data or bypass access
restrictions. The short bounded run proves no multiweek uptime, accuracy gain or
profitable strategy. Historical executable ROI remains unavailable after costs.

Use a dedicated supervised host with a private persistent database/research volume
and consistent backups for continued operation; a Codex task is not a 24/7 host.
7/14/30-day evidence, genuine new-result automatic triggering, separate-machine
restore, PostgreSQL, host reboot/disk-full and long-term load still need validation.
The private ignored snapshot contains the **isolated demonstration account**,
not the original financial account. Its six-model clean-directory/fresh-process
restoration passed. Preserve it and the original backup independently; Git carries
only sanitized evidence/manifests, not these private artifacts.

## Commands and delivery

Backend checks run from the root:

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check backend scripts
.venv/bin/ruff format --check backend scripts
.venv/bin/python -m pip check
git diff --check
```

Frontend checks run from `frontend/`:

```sh
npm run build
npx --no-install prettier --check src tests playwright.config.ts
npm test
```

Before Playwright starts a server, set `DATABASE_URL` and `RESEARCH_DIRECTORY`
to **new isolated test paths** and restore trusted champions there. The actual
run used `/tmp/phase6-baseline-cbtn2xiz/paper.db` and its restored `research/`.
Never run browser tests against the retained account. Test-owned servers disable
provider workers only for deterministic UI checks; worker validation uses real
sources separately. Chromium is `/usr/bin/chromium` in this environment.

To repeat the authorized real-source check, use an initialized read-only source
database and the independently verified trusted Phase 5 bundle:

```sh
.venv/bin/python scripts/smoke_phase6.py \
  --directory research/phase6-new-isolated-check \
  --seconds 95 --bundle research/phase5-models.tar.gz \
  --sha256 0507f39982d70b35d1f146258f48f256ecedbac98124f8590651151bbbc8c004 \
  --output research/phase6-new-check.json
```

The directory must not exist. The script copies only source sports/feed records,
halts its new paper account, never resets the source account, and checks retained
financial state before/after. Keep both DB and complete research directory when
backing up a registry; filesystem active aliases alone cannot restore promotions.

Git branch pushes succeed. The concrete `gh pr create --base main --head
phase6-autonomous-learning --body-file /tmp/phase6-pr-body.md` attempt failed with
`Post "https://api.github.com/graphql": Forbidden`. The applied policy excludes
`api.github.com`. The existing draft already includes that host; only startup
guidance was updated for Phase 6, preserving install script, repositories,
credentials and network configuration. The tool reports saved/requires-publish;
review/save/publish the draft before retrying, or manually open
https://github.com/V0ltzs/Kalshi-Auto-trader/pull/new/phase6-autonomous-learning
with base `main`. No PR was created by this task and no automatic merge occurred.

Evidence: [summary](reports/phase6_validation.json), [actual run](reports/phase6_continuous.json),
[models/patterns/uncertainty](reports/phase6_challengers.json),
[initial failures](reports/phase6_initial_failures.json),
[financial integrity](reports/phase6_financial_integrity.json),
[private snapshot manifest](reports/phase6_snapshot.json),
[restore](reports/phase6_restore.json). See [Phase 6](PHASE_6.md) for architecture,
API, manual approval, research methodology and Phase 7 requirements.
