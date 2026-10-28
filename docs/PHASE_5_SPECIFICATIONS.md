# PHASE 5 — AI MODEL RESTORATION, IMPROVEMENT & PROFITABILITY VALIDATION

## Repository
`V0ltzs/Kalshi-Auto-trader`

**Starting branch:** `main`

**Verified Phase 4 baseline commit:** `0cd06fe1e07165bb8b4982100a0d4f6902a2f423`

**New development branch:** `phase5-model-validation`

## PRIMARY OBJECTIVE

Phase 4 successfully implemented autonomous paper trading, START/STOP controls, background scanning, risk protections, equity tracking, and restart safety.

However, the latest validation identified three critical blockers:

1. Trained NFL/NBA model artifacts are missing from the runtime.
2. The configured licensed odds provider returned HTTP 401.
3. SportsDataIO injury-feed production entitlement is unconfirmed.

The real-data smoke test ran for 91.2 seconds, completed three cycles, inspected six NFL/NBA order books, and executed zero trades.

**Your job is to resolve or clearly document these blockers, improve the predictive models, and rigorously test whether the strategy can identify statistically credible profitable opportunities.**

Do not force trades, fabricate predictions, or weaken safety controls.

The entire application must remain PAPER-ONLY.

---

## STEP 1 — VERIFY AND PROTECT THE EXISTING PROJECT

Before modifying code:

1. Confirm shell, filesystem, and Git access.
2. Fetch the latest `main`.
3. Verify that Phase 4 functionality is present.
4. Inspect the current repository and existing tests.
5. Read:
   - `docs/PROJECT_SPECIFICATIONS.md`
   - `docs/VALIDATION.md`
   - `docs/IMPLEMENTATION_STATUS.md`
   - `docs/PHASE_4.md`
   - Existing model evaluation reports
6. Run the complete baseline test suite.
7. Create `phase5-model-validation`.
8. Commit and push work incrementally.

Preserve all Phase 1–4 functionality, including the emergency halt and paper-only execution.

Do not modify or delete existing production/development account records.

## STEP 2 — RESTORE TRAINED NFL/NBA MODELS

Investigate why trained model artifacts are absent.

Determine:

- Where model files are expected.
- Whether they were excluded by `.gitignore`.
- Whether training scripts can reproduce them.
- Whether the required historical datasets are available.
- Whether model versions and training configurations are documented.
- Whether models can be loaded in a clean cloud environment.

Implement a reproducible model-training and artifact-restoration workflow.

Requirements:

- Independently trained NFL and NBA models.
- Reproducible training commands.
- Explicit feature definitions.
- Versioned model metadata.
- Training dataset provenance.
- Model integrity checks.
- Compatible runtime loading.
- Safe behavior when artifacts are missing.
- No unverified automatic retraining in production.

Do not commit large binary model files unnecessarily.

If reproducible training is possible, train and evaluate the models.

If not, identify the exact missing inputs and report the blocker.

## STEP 3 — INVESTIGATE DATA PROVIDER ACCESS

Audit existing integrations with:

- Kalshi public market APIs
- The Odds API
- SportsDataIO
- Existing historical sports datasets

For The Odds API HTTP 401:

1. Verify that the configured secret is available without exposing it.
2. Inspect authentication header/query formatting.
3. Check the endpoint and subscription requirements.
4. Test a minimal authorized request.
5. Distinguish invalid credentials, missing entitlement, and unsupported endpoints where possible.
6. Report whether access was restored.

Never print, commit, or expose API keys.

For SportsDataIO:

- Verify which endpoints are accessible.
- Check production entitlement.
- Identify whether historical and current injury data are available.
- Determine which features cannot be populated.
- Preserve fail-closed behavior when critical inputs are missing.

Do not bypass paid-provider restrictions or invent missing data.

## STEP 4 — IMPROVE NBA PREDICTION MODEL

Evaluate the current NBA model against reproducible baselines.

Investigate features such as:

- Team offensive efficiency
- Defensive efficiency
- Recent performance
- Home-court advantage
- Rest days
- Back-to-back games
- Travel distance
- Strength of schedule
- Starting lineup availability
- Injuries
- Team roster changes
- Historical team ratings

Compare appropriate approaches:

- Logistic regression
- Elo-style ratings
- Gradient boosting
- XGBoost where appropriate
- Calibrated ensembles

Use chronological training and testing.

Only include features genuinely available before each game.

Evaluate accuracy, Brier score, log loss, calibration, and performance across seasons.

Choose the model with the strongest defensible out-of-sample performance, not simply the highest training accuracy.

## STEP 5 — IMPROVE NFL PREDICTION MODEL

Perform equivalent evaluation for NFL.

Investigate:

- Team strength
- Quarterback performance and availability
- Offensive efficiency
- Defensive efficiency
- Injuries
- Home-field advantage
- Rest
- Travel
- Weather
- Opponent strength
- Historical ratings
- Relevant roster changes

Use chronological evaluation and realistic pregame feature availability.

Compare simple and advanced models.

Avoid overfitting small NFL datasets.

Report model quality separately from NBA.

## STEP 6 — HIGH-CONFIDENCE PROBABILITY CALIBRATION

This is one of the most important parts of Phase 5.

Analyze predictions in these ranges:

- 50–60%
- 60–70%
- 70–80%
- 80–85%
- 85–90%
- 90–95%
- 95–100%

For each range, report:

- Prediction count
- Average predicted probability
- Actual win rate
- Confidence interval
- Calibration error
- Brier score
- Log loss

Calculate conservative probability estimates using statistically appropriate uncertainty methods.

Evaluate stability across seasons and teams.

Do not treat a model's raw 95% prediction as a validated 95% chance.

If insufficient evidence exists, mark the prediction as unqualified.

**Never artificially inflate model probabilities to generate trades.**

## STEP 7 — IMPROVE KALSHI OPPORTUNITY DETECTION

For every NFL/NBA contract:

1. Verify event identity.
2. Verify settlement rules.
3. Generate an independent model probability.
4. Calculate conservative probability.
5. Retrieve executable YES/NO prices.
6. Check actual order-book depth.
7. Estimate fees and slippage.
8. Calculate net expected ROI.
9. Check available account equity and exposure.
10. Record eligibility or rejection reasons.

Preserve all existing limits:

| Requirement | Value |
|---|---|
| Minimum conservative probability | 95% |
| Minimum net expected ROI | 2% |
| Maximum capital allocation | 70% |
| Protected reserve | 30% |
| Maximum per-trade equity risk | 1% |
| Maximum per-event exposure | 3% |
| Daily drawdown halt | 5% |

Do not lower these requirements automatically.

If zero opportunities qualify, execute zero trades.

## STEP 8 — BUILD A RESEARCH WATCHLIST

Add a dashboard section showing:

- 85%+ predicted opportunities
- 90%+ predicted opportunities
- 95%+ predicted opportunities

Display:

- Sport
- Event
- Contract
- YES/NO side
- Model probability
- Conservative probability
- Market price
- Estimated net ROI
- Available liquidity
- Model validation status
- Rejection reason

**Important:** The 85% and 90% thresholds are for observation only. They must not authorize automatic paper trades.

Provide filters and sorting to identify patterns in rejected opportunities.

## STEP 9 — HISTORICAL BACKTESTING

Build or improve rigorous walk-forward evaluation.

Requirements:

- Chronological training and testing
- No look-ahead leakage
- No outcome-derived features
- Actual historical market prices where available
- Realistic execution assumptions
- Fees and slippage
- Settlement verification
- Liquidity constraints
- Model version tracking
- Sensitivity analysis

Compare results against simple baselines.

Report:

- Total opportunities
- Qualified opportunities
- Simulated trades
- Win rate
- Net profit/loss
- ROI
- Maximum drawdown
- Fees
- Calibration performance
- Statistical uncertainty

If historical executable prices are unavailable, do not invent them.

Mark profitability as unmeasurable when the evidence is insufficient.

## STEP 10 — MODEL AND PERFORMANCE DASHBOARD

Expand the existing dashboard with:

### Model Quality

- NFL accuracy
- NBA accuracy
- Brier score
- Log loss
- Calibration charts
- Prediction confidence distribution
- High-confidence sample counts
- Model version comparisons

### Trading Research

- Opportunities detected
- Qualified opportunities
- Rejected opportunities
- Rejection categories
- Average predicted edge
- Estimated execution costs
- Historical simulated ROI

### Operational Monitoring

- Last successful prediction
- Model readiness
- Provider availability
- Missing data warnings
- Scanner heartbeat
- Worker health
- Emergency halt status

Do not fabricate performance or display unavailable metrics as zero.

## STEP 11 — PREPARE EXTENDED PAPER OBSERVATION

Create a framework for collecting real forward-looking evidence over 7, 14, and 30 days.

Record:

- Timestamped predictions
- Model versions
- Market prices
- Order-book snapshots
- Qualified opportunities
- Rejected opportunities
- Simulated fills
- Settlement results
- Equity changes
- Fees
- Slippage
- Operational failures

Ensure records survive backend restarts.

Maintain existing STOP, restart-OFF, and emergency halt behavior.

Do not claim that a multiweek observation period has completed during a short Codex task.

Provide instructions for running the backend on an always-on server.

## STEP 12 — SECURITY AND REGRESSION TESTS

Add tests for:

- Missing model artifacts
- Corrupt model files
- Model version mismatch
- Provider HTTP 401/403/429
- Missing injuries
- Stale data
- Uncalibrated predictions
- Insufficient high-confidence samples
- Data leakage
- Incorrect event mapping
- Fee calculation errors
- Insufficient order-book depth
- Negative expected ROI
- Duplicate orders
- Concurrent execution
- STOP during execution
- Emergency halt persistence
- Restart authorization reset
- Reserve and allocation violations
- Maximum drawdown
- Historical reporting gaps

Preserve all existing tests.

## STEP 13 — REAL-DATA VALIDATION

Run a bounded real-data smoke test using actual available Kalshi NFL/NBA markets.

Confirm:

1. Models load correctly when valid artifacts exist.
2. Genuine predictions can be generated when required inputs are available.
3. Market contracts are matched to the correct events.
4. Conservative probabilities are computed.
5. Real executable order books are inspected.
6. Qualification rules remain enforced.
7. No trades are forced.
8. Existing emergency halts remain unchanged.
9. No live trading is possible.
10. The system fails safely when licensed data is unavailable.

Separate genuine real-data observations from synthetic test fixtures.

## STEP 14 — FINAL VALIDATION AND DELIVERY

Run:

- Complete backend test suite
- Complete browser test suite
- Frontend production build
- Python lint
- Formatting checks
- Dependency checks
- Model validation tests
- Real-data smoke test where accessible

Fix failures without removing safeguards.

Update:

- `docs/VALIDATION.md`
- `docs/IMPLEMENTATION_STATUS.md`
- Model documentation
- Research evaluation reports
- Deployment instructions where necessary

Commit and push changes incrementally to `phase5-model-validation`.

Open a pull request targeting `main`.

**Do not merge automatically.**

## FINAL REPORT

Provide:

1. Branch name and PR URL
2. Commit hashes
3. Number of passing tests
4. Whether NFL model restoration succeeded
5. Whether NBA model restoration succeeded
6. NFL model accuracy and Brier score
7. NBA model accuracy and Brier score
8. High-confidence prediction counts
9. Number of opportunities passing the conservative 95% threshold
10. Number passing the 2% net ROI requirement
11. Whether odds API access works
12. Whether injury data access works
13. Historical net profitability, if defensibly measurable
14. Remaining blockers
15. Readiness for extended unattended paper observation

## NON-NEGOTIABLE REQUIREMENTS

- PAPER TRADING ONLY.
- Never submit real-money Kalshi orders.
- Never weaken the 95% probability requirement.
- Never weaken the 2% expected ROI requirement.
- Never bypass emergency stops.
- Never fabricate data or profitability.
- Never expose API credentials.
- Never force trades.
- Preserve all existing Phase 1–4 functionality.

**The objective is to build the most accurate, statistically defensible NFL/NBA prediction system possible using legitimately available data, while preserving strict execution safety.**