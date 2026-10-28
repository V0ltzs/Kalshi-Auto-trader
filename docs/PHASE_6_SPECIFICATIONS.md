# PHASE 6 — AUTONOMOUS AI LEARNING, CONTINUOUS MODEL IMPROVEMENT & PAPER TRADING

## Repository

**Repository:** `V0ltzs/Kalshi-Auto-trader`

**Starting branch:** `main`

**Development branch:** `phase6-autonomous-learning`

**Goal:** Build a reliable, continuously operating AI research and paper-trading platform that learns from newly completed NFL/NBA games, automatically trains and evaluates improved models, discovers useful predictive patterns, and accumulates forward-looking evidence without risking real money.

---

# PROJECT CONTEXT

Phases 1–5 established:

- FastAPI backend and React frontend.
- NFL and NBA prediction models.
- Kalshi order-book ingestion.
- Autonomous paper-trading scanner.
- START/STOP controls.
- Emergency halt.
- Portfolio allocation and risk protections.
- Model restoration and reproducibility.
- Chronological model validation.
- Probability calibration and uncertainty estimation.
- Research dashboard.
- Forward-observation infrastructure.
- Historical replay and sensitivity testing.

Phase 5 reported:

| Metric | NFL | NBA |
|---|---:|---:|
| Held-out games | 855 | 3,944 |
| Accuracy | 63.45% | 65.99% |
| Brier score | 0.225225 | 0.211824 |
| Log loss | 0.641778 | 0.611658 |
| Conservative 95% qualifiers | 0 | 0 |

Phase 5 also reported 219 backend tests and 7 browser tests passing.

Neither challenger model established an improvement over the established ensembles.

Historical executable profitability remains unmeasurable. The Odds API usage quota and SportsDataIO production injury entitlement remain unresolved.

**Important:** Verify all of this against the actual latest `main`. Do not assume a previous phase is merged or that a feature exists merely because it was reported.

# PRIMARY OBJECTIVE

Create an autonomous research loop:

**Collect data → Identify completed games → Build point-in-time datasets → Train challenger models → Validate against champion models → Report findings → Request promotion approval → Continue paper trading → Repeat.**

The system should improve its ability to research and evaluate models over time.

It must not claim that model accuracy will necessarily increase.

---

# STEP 1 — REPOSITORY VERIFICATION

Before implementing anything:

1. Fetch the latest `main`.
2. Confirm Phase 5 is merged.
3. Review the Phase 5 validation and implementation documentation.
4. Verify model artifacts can be restored.
5. Confirm the current champion NFL and NBA models.
6. Run the existing backend and browser tests.
7. Verify existing risk controls.
8. Create `phase6-autonomous-learning`.

If Phase 5 is not present, stop and report the discrepancy.

Do not silently rebuild earlier phases or overwrite trusted model artifacts.

# STEP 2 — BUILD THE AUTONOMOUS LEARNING ENGINE

Create a background learning service independent of the paper-trading worker.

Responsibilities:

- Detect newly completed NFL/NBA games.
- Retrieve authorized final results.
- Validate event identity and settlement status.
- Store immutable historical observations.
- Determine whether sufficient new data exists for retraining.
- Schedule training jobs.
- Train candidate models.
- Evaluate candidates.
- Generate research reports.
- Notify the dashboard of results.

The service must operate independently of paper-trading START/STOP.

Stopping paper trading must not corrupt research data or interrupt a safe checkpoint.

An emergency halt must continue to block all paper execution. It must never be cleared by research activity.

# STEP 3 — AUTOMATED DATA COLLECTION

Implement a durable, restart-safe ingestion pipeline.

Collect available authorized information, including:

- NFL/NBA schedules.
- Final scores.
- Team performance.
- Historical team ratings.
- Rest days.
- Back-to-back games.
- Recent scoring performance.
- Opponent strength.
- Kalshi contract metadata.
- Market prices.
- Order-book snapshots.
- Contract settlement information.
- Model predictions made before game start.

Where legitimately accessible, also collect:

- Injury information.
- Starting lineups.
- Quarterback availability.
- Weather.
- Advanced team statistics.
- Other relevant point-in-time features.

Every record must include:

- Source.
- Retrieval timestamp.
- Event timestamp.
- Availability timestamp where verifiable.
- Data version.
- Data quality status.
- Relevant event identifier.

Never use information that became available after a prediction's cutoff.

Do not invent missing inputs.

Do not bypass provider restrictions or exceed API quotas.

# STEP 4 — AUTOMATED RETRAINING SCHEDULER

Build a scheduler that can retrain models without requiring the user to manually launch every experiment.

Default behavior:

- Check for newly finalized games periodically.
- Run a lightweight research update daily.
- Evaluate retraining eligibility weekly.
- Allow a manual retraining request from the dashboard.
- Avoid unnecessary retraining when no meaningful new data exists.

These intervals must be configurable.

Requirements:

- Persistent job queue or equivalent durable scheduling.
- Idempotent execution.
- No duplicate training jobs.
- Safe restart recovery.
- Bounded resource usage.
- Training timeouts.
- Failure retries with backoff.
- Clear failure reports.
- No overlapping promotion operations.
- Per-league training isolation.

Do not rely on a short-lived Codex task as an always-on production server.

# STEP 5 — CHAMPION VS. CHALLENGER SYSTEM

Implement separate champion and challenger model registries.

**Champion:** Current validated model used for paper-trading predictions.

**Challenger:** Newly trained experimental model.

For each challenger, record:

- Unique model version.
- Training date.
- Dataset version.
- Feature configuration.
- Training cutoff.
- Algorithm.
- Hyperparameters.
- Accuracy.
- Brier score.
- Log loss.
- Calibration.
- Confidence intervals.
- Performance by season.
- Performance by league.
- Comparison with champion.

A challenger must never replace a champion merely because its training accuracy is higher.

Use chronological walk-forward evaluation and paired comparisons on appropriate untouched evaluation data.

Maintain an immutable record of every promotion and rollback.

# STEP 6 — AUTOMATED MODEL EXPERIMENTS

Build a bounded experiment framework that tests plausible model improvements.

Candidates may include:

- Logistic regression.
- Elo-based models.
- Gradient boosting.
- XGBoost.
- Calibrated ensembles.
- Alternative feature windows.
- Recency weighting.
- Improved opponent-strength features.
- Rest and schedule effects.
- League-specific model architectures.

Use sensible search budgets.

Do not launch unbounded hyperparameter searches or expensive training loops.

Use separate experimental configurations for NFL and NBA.

Research must prioritize generalization and calibration over fitting historical noise.

# STEP 7 — AUTOMATED PATTERN DISCOVERY

Create a research module that investigates relationships between available pregame features and outcomes.

Potential research questions:

- Does rest affect prediction reliability?
- How do back-to-back games affect NBA outcomes?
- Do home-field advantages vary across seasons?
- Are recent team ratings predictive beyond long-term ratings?
- Are certain model errors concentrated in specific circumstances?
- Do predictions become less reliable after major roster changes?
- Are there recurring differences between model probabilities and market prices?

For each candidate pattern, report:

1. Hypothesis.
2. Dataset.
3. Sample size.
4. Estimated effect.
5. Uncertainty.
6. Out-of-sample result.
7. Stability across seasons.
8. Whether it improves the champion model.

Correct for multiple comparisons where appropriate.

Label exploratory findings clearly.

**Never treat correlation as proof of a profitable trading opportunity.**

# STEP 8 — AUTOMATED MODEL EVALUATION

For every new model, calculate:

- Accuracy.
- Brier score.
- Log loss.
- Expected calibration error.
- Reliability diagrams.
- Performance by season.
- Performance by team.
- Performance by probability band.
- High-confidence sample counts.
- Confidence intervals.
- Performance versus the current champion.

Use nested chronological validation where practical.

Maintain untouched forward evidence for final assessment.

Do not repeatedly tune against the same held-out test set and then describe it as independent validation.

A model with better accuracy but worse calibration should not automatically win.

# STEP 9 — MODEL PROMOTION GATE

Implement a strict promotion approval process.

A challenger may be recommended for promotion only when:

- Training completed successfully.
- Dataset integrity checks pass.
- No leakage is detected.
- Model artifacts are reproducible.
- Calibration is acceptable.
- Out-of-sample performance demonstrates credible improvement.
- Statistical uncertainty is reported.
- No critical regression exists.
- Runtime compatibility tests pass.
- Paper-trading safety tests pass.

**Default promotion policy: MANUAL APPROVAL REQUIRED.**

The system may automatically train, test, reject, and recommend models.

It must not automatically activate a new champion model.

Add dashboard controls to:

- Review challenger evidence.
- Approve promotion.
- Reject challenger.
- View model history.
- Roll back to a prior verified champion.

Promotion and rollback must be authenticated, atomic, auditable, and safe across concurrent workers.

If approval or verification fails, retain the existing champion.

# STEP 10 — CONTINUOUS PAPER TRADING

Preserve the existing autonomous paper-trading engine.

The bot should continue to:

1. Scan supported NFL/NBA Kalshi markets.
2. Identify correctly matched events.
3. Generate champion-model probabilities.
4. Calculate conservative probabilities.
5. Inspect executable order-book prices.
6. Calculate expected ROI after estimated costs.
7. Apply all existing risk limits.
8. Simulate qualifying trades.
9. Record simulated fills.
10. Track settlement and paper equity.

Preserve these requirements:

| Rule | Limit |
|---|---|
| Minimum conservative probability | 95% |
| Minimum net expected ROI | 2% |
| Maximum portfolio allocation | 70% |
| Protected cash reserve | 30% |
| Maximum equity risk per trade | 1% |
| Maximum event exposure | 3% |
| Daily drawdown halt | 5% |

Preserve additional existing team/week exposure rules.

Never lower qualification thresholds to increase trade frequency.

Zero qualifying trades is an acceptable outcome.

The bot must remain PAPER-ONLY.

# STEP 11 — SHADOW MODEL EVALUATION

Allow challengers to make predictions alongside the champion without influencing execution.

For each market:

- Record champion probability.
- Record challenger probability.
- Record conservative estimates.
- Record model disagreement.
- Record executable market prices.
- Record hypothetical eligibility.
- Record eventual outcomes.

Use the same event definitions and observation cutoff.

Challengers must not authorize paper trades.

This enables direct forward comparisons before promotion.

# STEP 12 — AI LEARNING DASHBOARD

Add an **AI Learning** section to the React dashboard.

Display:

### Learning Status

- Research engine ON/OFF.
- Last data collection.
- Last training attempt.
- Next scheduled evaluation.
- Newly collected games.
- Training job status.
- Provider availability.
- Current errors.

### Active Models

- NFL champion version.
- NBA champion version.
- Accuracy.
- Brier score.
- Log loss.
- Calibration.
- Training cutoff.

### Challenger Models

- Candidate name.
- Algorithm.
- Dataset version.
- Evaluation metrics.
- Comparison with champion.
- Promotion eligibility.
- Approval status.

### Learning History

- Training attempts.
- Successful experiments.
- Failed experiments.
- Rejected models.
- Approved promotions.
- Rollbacks.
- Feature research findings.

### Paper Trading

Continue displaying existing paper-trading performance, exposure, cash reserve, and risk controls.

Never display missing metrics as fabricated zeros.

# STEP 13 — LONG-TERM LEARNING ANALYTICS

Track whether the system actually improves over time.

Create historical visualizations for:

- Champion accuracy.
- Brier score.
- Log loss.
- Calibration error.
- Challenger performance.
- Number of completed training jobs.
- Number of successful promotions.
- Prediction sample size.
- Forward prediction performance.
- Paper-trading net results where measurable.

Distinguish historical backtests from forward observations.

Do not claim improvement unless supported by independent evaluation.

# STEP 14 — DATA AND MODEL STORAGE

Ensure the learning system can survive restarts and deployment changes.

Persist:

- Data collection checkpoints.
- Training schedules.
- Training job records.
- Experiment results.
- Champion/challenger registry.
- Model metadata.
- Approval decisions.
- Promotion history.
- Model rollback history.
- Forward predictions.
- Research reports.

Use PostgreSQL or the project's established persistent database for metadata.

Use durable, private artifact storage for model files.

Verify artifact hashes before loading.

Do not deserialize untrusted model files.

Never expose credentials through logs, APIs, or frontend code.

# STEP 15 — RELIABILITY AND FAILURE RECOVERY

Test:

- Backend restart during data ingestion.
- Restart during training.
- Interrupted model evaluation.
- Duplicate scheduled jobs.
- Missing model artifacts.
- Corrupt model artifacts.
- Stale provider data.
- API quota exhaustion.
- Provider authentication failure.
- Database interruption.
- Concurrent promotion attempts.
- Unauthorized promotion requests.
- Failed model rollback.
- Incomplete final scores.
- Conflicting settlements.
- Stale challenger predictions.
- Champion replacement during an active paper-trading cycle.

A research failure must never compromise financial records or execution safeguards.

The system must fail safely.

# STEP 16 — AUTONOMOUS OPERATION VALIDATION

Run bounded end-to-end validation of the complete learning loop.

Verify:

1. Genuine new games can be ingested.
2. Data validation rejects invalid records.
3. The scheduler can initiate training.
4. A challenger model can be trained.
5. Evaluation results are generated.
6. A weak challenger is rejected.
7. A qualified challenger can be submitted for approval.
8. The champion remains unchanged without approval.
9. An approved promotion works safely in controlled tests.
10. Rollback works.
11. Paper trading continues independently.
12. Restart recovery works.
13. Existing emergency halts remain intact.
14. Live-money execution remains impossible.

Use synthetic fixtures only for explicitly labeled test scenarios.

Do not claim multiweek autonomous operation from a short test.

# STEP 17 — DOCUMENTATION AND TESTING

Run the complete validation suite:

- Backend tests.
- Browser tests.
- Frontend production build.
- Lint.
- Formatting.
- Dependency checks.
- Training reproducibility checks.
- Scheduler tests.
- Model promotion tests.
- Rollback tests.
- Paper-trading regression tests.
- Real-data smoke test where authorized data is available.

Update:

- `docs/VALIDATION.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/PHASE_6.md`
- Deployment documentation.
- Model-training documentation.
- Research methodology.
- API documentation where applicable.

Document all unresolved provider limitations.

# STEP 18 — COMMIT AND DELIVERY

Commit changes incrementally to:

`phase6-autonomous-learning`

Push the branch to GitHub.

Create a pull request targeting `main`.

Do not merge automatically.

Provide a final report including:

1. Commit hashes.
2. Pull request URL.
3. Backend test count.
4. Browser test count.
5. Whether autonomous data collection works.
6. Whether scheduled retraining works.
7. Whether challenger evaluation works.
8. Whether shadow predictions work.
9. Whether manual model promotion works.
10. Whether rollback works.
11. NFL champion metrics.
12. NBA champion metrics.
13. Number of newly evaluated models.
14. Number of verified improvements.
15. Whether continuous paper trading remains functional.
16. Whether live trading remains disabled.
17. Remaining blockers.
18. Requirements for Phase 7.

---

# NON-NEGOTIABLE SAFETY REQUIREMENTS

- PAPER TRADING ONLY.
- No real-money Kalshi order submission.
- No live trading credentials in the research environment.
- No automatic champion promotion.
- No fabricated training data.
- No fabricated model improvements.
- No leakage from future game results.
- No unbounded training loops.
- No weakening of risk limits.
- No bypassing emergency halts.
- No model deployment without integrity verification.
- No claim of profitability without defensible evidence.

# FINAL OBJECTIVE

At the end of Phase 6, the system should be capable of autonomously collecting new sports data, training challenger models, discovering and testing predictive patterns, measuring model quality, and recommending verified improvements.

The champion model should remain stable until an authorized promotion is approved.

The existing autonomous paper-trading system should remain fully operational and completely isolated from real-money execution.

**Build a genuine automated machine-learning research system—not a bot that simply increases its own confidence scores.**