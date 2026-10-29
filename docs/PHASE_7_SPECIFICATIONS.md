# PHASE 7 — PRODUCTION READINESS, DURABLE DEPLOYMENT & FORWARD MODEL VALIDATION

## Repository

Repository: `V0ltzs/Kalshi-Auto-trader`

Phase 6 branch: `phase6-autonomous-learning`

New branch: `phase7-forward-validation`

Target branch: `main`, subject to the existing Phase 6 merge status.

## Mission

Turn the Phase 6 autonomous research system into a reliably deployable, continuously operating, paper-only platform that gathers forward-looking prediction evidence and measures whether model quality genuinely improves.

Phase 7 must prioritize:

1. Durable infrastructure.
2. Reliable autonomous operation.
3. Authorized data availability.
4. Forward prediction tracking.
5. Statistically defensible model comparisons.
6. Operational monitoring and recovery.
7. Reproducible deployment.

Do not optimize for a larger number of trades or artificially higher accuracy.

## Phase 6 baseline

The following results were reported and must be independently verified against the repository:

- 270 backend tests and 10 browser tests passed.
- Four NBA challenger configurations evaluated.
- Four shadow records recorded across one game.
- Zero verified model improvements.
- No champion promotions.
- Three paper-scanning cycles and six real order-book snapshots during a 96-second isolated check.
- Restart preserved research records, OFF status, and emergency halt.
- Live trading remained disabled.

Current champions:

| Metric | NFL | NBA |
|---|---:|---:|
| Held-out games | 855 | 3,944 |
| Accuracy | 63.45% | 65.99% |
| Brier score | 0.225225 | 0.211824 |
| Log loss | 0.641778 | 0.611658 |

Outstanding blockers include licensed odds quota, confirmed injury-data entitlement, sufficient resolved forward observations, and dedicated-host/PostgreSQL durability validation.

Treat these metrics as historical baselines, not proof of future performance.

# STEP 1 — VERIFY BRANCH AND RELEASE STATUS

Before modifying files:

1. Inspect the latest Git state.
2. Verify Phase 6 commit `8cfa74c05886672eef65bf8be81b2ca29f9f43e6` and its preceding commits.
3. Confirm the Phase 6 branch is available and complete.
4. Check whether a Phase 6 pull request already exists and whether it has been merged.
5. Review the current startup guidance, validation documentation, and deployment assumptions.
6. Run existing tests before changes.

Branch rules:

- Never discard Phase 6 changes.
- Never force-push over another person's work.
- Never merge Phase 6 automatically.
- If Phase 6 is already merged, branch from the updated `main`.
- If Phase 6 is not merged, build Phase 7 from the verified Phase 6 branch and document the dependency. Avoid creating a misleading PR that silently omits Phase 6.
- Keep `main` unchanged throughout implementation.

Report the actual branch and commit before proceeding.

# STEP 2 — PRODUCTION DEPLOYMENT DESIGN

Assess the current architecture and implement a documented deployment configuration for a dedicated, persistent host.

The deployment must support:

- FastAPI backend.
- React production frontend.
- PostgreSQL database.
- Durable model artifact storage.
- Background research scheduler.
- Independent paper-trading worker.
- Health monitoring.
- Graceful shutdown.
- Restart recovery.
- Secure configuration management.

Use the project's established technologies where possible.

Do not introduce unnecessary infrastructure or rewrite working components merely for architectural novelty.

If deployment credentials or hosting access are unavailable, prepare and test the deployment configuration locally. Do not claim that a production deployment occurred when it did not.

# STEP 3 — POSTGRESQL DURABILITY

Complete an end-to-end persistence audit.

Verify that the following survive actual process restarts and database reconnections:

- Ingestion checkpoints.
- Completed-game records.
- Prediction records.
- Shadow predictions.
- Training jobs.
- Experiment results.
- Model metadata.
- Promotion decisions.
- Paper portfolio and trade history.
- Risk state.
- STOP/START state.
- Emergency halt state.
- Audit history.

Requirements:

- Database migrations are versioned and repeatable.
- Transactions protect related financial and research records.
- Duplicate events cannot create duplicate settlements.
- Unique identifiers prevent duplicate prediction records.
- Concurrent workers cannot corrupt shared state.
- Failed migrations do not silently destroy data.
- Database backups can be restored and verified.
- Artifact references remain valid after restoration.

Test a real PostgreSQL instance if available.

SQLite or in-memory tests alone do not satisfy PostgreSQL durability validation.

Never delete or rewrite the original financial records to simplify testing.

# STEP 4 — RELIABLE BACKGROUND WORKERS

Harden the autonomous research and paper-trading workers.

Implement or verify:

- Durable job scheduling.
- Idempotent ingestion.
- Safe retry behavior.
- Exponential backoff.
- Job timeouts.
- Worker heartbeats.
- Graceful shutdown.
- Restart recovery.
- Stale-job detection.
- Bounded resource consumption.
- Concurrency protection.
- Separate worker health states.

A restarted process must not assume a previous task completed successfully merely because it was scheduled.

Separate these states clearly:

- Research engine enabled.
- Training enabled.
- Paper trading enabled.
- Emergency halt active.
- Data provider available.
- Model ready.
- Database healthy.

A research worker must never clear an emergency halt or silently enable paper trading.

Do not activate paper trading automatically on deployment or restart.

# STEP 5 — AUTHORIZED DATA PROVIDERS

Investigate the current data-provider blockers.

## Licensed odds data

Determine:

- Which provider is configured.
- Whether the API key exists in the deployment environment.
- Whether the subscription permits the required leagues and historical access.
- Whether the quota supports the planned polling frequency.
- Whether usage limits and costs are documented.

## Injury data

Determine:

- Whether SportsDataIO credentials are configured.
- Whether the current subscription permits the required injury endpoints.
- Whether the required historical data is actually available.
- Whether the information was available before each prediction cutoff.

## Kalshi market data

Verify:

- Event identity matching.
- Contract identity matching.
- Correct YES/NO price interpretation.
- Order-book freshness.
- Executable price calculations.
- Fee estimates.
- Market settlement matching.

Implement provider health indicators, quota tracking, and graceful degradation.

Never bypass subscription restrictions, invent provider entitlements, scrape prohibited endpoints, or substitute synthetic data for live production observations.

If access is unavailable, label the capability BLOCKED and continue with supported functions.

Do not expose secrets in logs, source code, API responses, or frontend bundles.

# STEP 6 — FORWARD PREDICTION LEDGER

Create a durable, immutable ledger of genuine predictions made before their corresponding games begin.

Each record must include:

- Unique prediction ID.
- League and event ID.
- Event start time.
- Prediction timestamp.
- Data availability cutoff.
- Champion model version.
- Model artifact hash.
- Feature configuration.
- Predicted probability.
- Calibrated probability.
- Uncertainty estimate, when supported.
- Relevant market probability.
- Data provenance.
- Prediction validity status.

Once the event begins, the original prediction must not be overwritten.

Corrections must be recorded as separate auditable events.

After the game finishes:

1. Retrieve the authorized final result.
2. Verify the event match.
3. Resolve the prediction.
4. Calculate the appropriate metrics.
5. Preserve the original prediction and result provenance.

Never use postgame information in a pregame feature set.

Historical replay must remain separate from genuine forward predictions.

# STEP 7 — SHADOW PREDICTIONS AND CHALLENGER TRACKING

Run champion and challenger models against the same eligible events.

Persist their predictions before outcomes are known.

Record:

- Champion probability.
- Challenger probability.
- Prediction disagreement.
- Calibration information.
- Market probability at the recorded cutoff.
- Model version and data version.
- Eventual outcome.
- Resolution status.

Shadow predictions must not authorize trades.

The system must support multiple challenger versions without confusing their records.

Rejected challengers must remain available for historical comparison.

Do not allow a challenger to access future outcomes or change its recorded predictions retroactively.

# STEP 8 — STATISTICALLY DEFENSIBLE FORWARD VALIDATION

Implement a dedicated evaluation pipeline for resolved forward predictions.

Measure:

- Accuracy.
- Brier score.
- Log loss.
- Calibration.
- Sample size.
- Confidence intervals.
- Performance by league.
- Performance by season or time period.
- Performance by probability band.
- Missing-data rates.
- Champion-versus-challenger differences.

Use paired comparisons on the same events wherever possible.

Account for dependence between observations when calculating uncertainty.

Use appropriate statistical methods for calibration and multiple comparisons.

Define minimum sample requirements before evaluation begins. Justify these requirements based on statistical precision and the intended use.

Do not declare a model superior because of a few successful games.

Do not repeatedly tune models against the same forward evaluation sample and then continue calling that sample independent.

Keep a final untouched evaluation period for major model comparisons.

The system must be able to report:

- Improvement supported by evidence.
- No statistically convincing difference.
- Challenger regression.
- Insufficient evidence.

All four are legitimate outcomes.

# STEP 9 — MODEL GOVERNANCE

Preserve the champion/challenger architecture from Phase 6.

Default policy remains:

**MANUAL APPROVAL REQUIRED FOR CHAMPION PROMOTION.**

A model must not be promoted solely because it has better accuracy.

Evaluate proper scoring rules, calibration, generalization, operational compatibility, and statistical uncertainty.

Before promotion:

- Validate artifact integrity.
- Verify training-data provenance.
- Check for leakage.
- Reproduce evaluation results.
- Run compatibility tests.
- Confirm the promotion is authorized.
- Preserve the previous champion.
- Record an immutable audit entry.

Test rollback against a verified previous model.

Do not promote any model as part of the deployment process.

Do not change the current NFL or NBA champions unless I explicitly approve a promotion after reviewing the evidence.

# STEP 10 — PAPER-TRADING RELIABILITY

Preserve the existing paper-only trading system.

Verify all established safeguards remain effective:

- Minimum conservative probability: 95%.
- Minimum net expected ROI: 2%.
- Maximum portfolio allocation: 70%.
- Protected cash reserve: 30%.
- Maximum equity risk per trade: 1%.
- Maximum event exposure: 3%.
- Daily drawdown halt: 5%.
- All additional existing exposure limits.
- Persistent emergency halt.
- START/STOP controls.
- Accurate settlement accounting.

Verify all thresholds against the existing implementation rather than creating duplicate or contradictory configurations.

A market qualifies only if its event identity, market price, fees, and execution assumptions are sufficiently reliable.

Never lower thresholds to increase trade volume.

Do not report paper fills as real executions.

Do not enable real-money order submission.

# STEP 11 — MONITORING AND ALERTS

Add an operational monitoring page to the existing dashboard.

Display:

- Backend health.
- PostgreSQL connectivity.
- Worker heartbeats.
- Last successful ingestion.
- Last resolved game.
- Latest valid prediction.
- Unresolved prediction count.
- Training queue status.
- Failed jobs.
- Provider connectivity.
- Quota status when available.
- Current model versions.
- Paper-trading state.
- Emergency halt state.
- Last successful backup.
- Latest restoration test.
- Data freshness.

Distinguish warnings from critical failures.

Never represent unavailable information as a healthy status or a fabricated zero.

Provide actionable error messages without revealing credentials or sensitive operational data.

Use structured logs and bounded log retention.

# STEP 12 — BACKUP AND DISASTER RECOVERY

Implement a documented backup strategy for PostgreSQL and model artifacts.

Verify:

- Backups are created successfully.
- Retention is configurable.
- Backup files are protected.
- Artifact hashes can be checked.
- Database restoration works.
- Model versions remain consistent with their metadata.
- Financial records remain intact after restoration.
- Emergency halt state is restored safely.
- Paper trading remains disabled after recovery unless explicitly enabled by an authorized user.

Perform an actual restoration test in an isolated environment.

A successful backup command alone is not proof that the backup is restorable.

# STEP 13 — PERFORMANCE AND RESOURCE MANAGEMENT

Measure:

- Ingestion latency.
- Prediction latency.
- Training duration.
- Memory consumption.
- Database query performance.
- Scheduler backlog.
- Worker restart behavior.

Add sensible limits to expensive jobs.

Do not run unbounded retraining loops.

Do not retrain models simply because a timer elapsed if no meaningful new information is available.

Do not block paper-trading controls while training is in progress.

Document recommended host resources based on observed measurements rather than invented requirements.

# STEP 14 — LONG-RUNNING VALIDATION

Execute a bounded operational test that covers:

1. Initial startup.
2. Database connection.
3. Provider health checks.
4. New-data ingestion where available.
5. Prediction recording.
6. Shadow prediction recording.
7. Scheduled research execution.
8. Training queue recovery.
9. Worker interruption and restart.
10. Database interruption and reconnection.
11. Duplicate event handling.
12. Paper-trading STOP/START.
13. Emergency halt preservation.
14. Backup and restoration.
15. Dashboard health reporting.

Use genuine authorized data for live-data claims.

Synthetic fixtures are permitted for isolated tests only and must be labeled.

Report exact test durations, observation counts, and failures.

A short smoke test must not be described as proof of weeks of reliability.

Do not fabricate resolved forward samples when insufficient games have occurred.

# STEP 15 — PROVIDER AND EVIDENCE READINESS REPORT

Produce a report that explicitly separates:

**Verified**
- Features demonstrated by passing tests.
- Genuine predictions recorded.
- Genuine games resolved.
- Actual database restoration.
- Real provider access verified.

**Blocked**
- Missing credentials.
- Insufficient provider quota.
- Missing entitlement.
- Hosting access unavailable.
- Insufficient forward observations.

**Not yet proven**
- Sustained uptime.
- Long-term model improvement.
- Positive paper-trading expectancy.
- Profitability after execution costs.
- Performance in new seasons.

If the platform lacks access to a dedicated host, do not claim continuous production operation.

If there are too few resolved forward games, report insufficient evidence.

# STEP 16 — TESTING AND DOCUMENTATION

Run the complete existing suite and add coverage for Phase 7.

Required checks:

- Backend tests.
- Browser tests.
- Production frontend build.
- Lint and formatting.
- Dependency and security checks.
- PostgreSQL integration tests.
- Migration tests.
- Restart and recovery tests.
- Backup restoration tests.
- Prediction-ledger immutability.
- Data leakage prevention.
- Statistical evaluation tests.
- Provider quota handling.
- Model promotion authorization.
- Paper-trading regression tests.
- Emergency halt regression tests.

Update:

- `docs/VALIDATION.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/PHASE_7.md`
- Deployment and startup documentation.
- Database backup and restoration runbook.
- Forward validation methodology.
- Provider configuration guide.

Report exact test results. Do not invent passing counts.

# STEP 17 — GIT AND DELIVERY

Commit changes incrementally to:

`phase7-forward-validation`

Push the branch if authorized network access is available.

Do not force-push.

Do not merge automatically.

If GitHub access remains blocked, leave the branch intact and provide the exact manual recovery steps.

Check the Phase 6 pull request status before preparing a Phase 7 PR. Clearly identify whether Phase 7 depends on unmerged Phase 6 changes.

Do not claim a PR was created unless its URL is verified.

# FINAL REPORT

Provide:

1. Starting and ending commit hashes.
2. Branch name.
3. Pull request status.
4. Backend test count.
5. Browser test count.
6. PostgreSQL integration results.
7. Backup and restoration results.
8. Deployment configuration status.
9. Provider access and quota status.
10. Number of genuine forward predictions.
11. Number of resolved forward predictions.
12. NFL champion metrics.
13. NBA champion metrics.
14. Champion/challenger comparison.
15. Whether any improvement is statistically supported.
16. Paper-trading status.
17. Confirmation that live trading remains disabled.
18. Outstanding blockers.
19. Exact steps needed to begin sustained forward validation.

# NON-NEGOTIABLE REQUIREMENTS

- Paper trading only.
- No real-money order submission.
- No automatic champion promotion.
- No weakening of risk limits.
- No bypassing emergency halts.
- No fabricated predictions or outcomes.
- No future-data leakage.
- No unverified profitability claims.
- No false claims of continuous uptime.
- No destructive modification of original financial records.
- No merging without approval.

## Definition of done

Phase 7 is complete when the repository contains a verified deployment and recovery path, durable forward-prediction records, reliable evaluation of resolved predictions, documented provider readiness, and a tested operational monitoring system.

If external credentials, licensed data, hosting access, or enough completed games are unavailable, finish all work that can be safely verified and document the remaining blockers.

The final objective is to determine, with honest and reproducible evidence, whether the autonomous learning system becomes more predictive over time—not to make the dashboard report that it does.