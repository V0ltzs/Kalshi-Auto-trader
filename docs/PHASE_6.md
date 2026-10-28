# Autonomous research, stable champions and manual promotion

Phase 6 starts from verified main `d5c6eb516c6c4bd4ce9977e43c32c8903f9c827d`
(Phase 5 merge PR #2) and is developed on `phase6-autonomous-learning`.
The [complete request](PHASE_6_SPECIFICATIONS.md) supplements the unchanged
[master specification](PROJECT_SPECIFICATIONS.md). No automatic merge is performed.
All earlier paper controls, data providers, models, observations and tests remain.

## Operation and default authority

The backend owns a research scheduler and heartbeat separately from paper workers.
Training runs in an offline subprocess. Closing the browser or switching paper
trading OFF does not stop research. Emergency STOP continues to block all paper
execution; research never clears it, starts the bot, changes risk policy or sells
holdings. Paper always boots OFF. Research ON/OFF persists across restarts.

Research is enabled initially by `LEARNING_ENABLED=true`. OFF pauses new learning
work/shadows; an active training job may finish its safe checkpoint. Ordinary
paper-safety sports/market recording continues independently. Application shutdown
terminates the training process group and preserves a fenced retry checkpoint.

| Setting | Default |
| --- | --- |
| `LEARNING_POLL_SECONDS` | 30 |
| `LEARNING_COLLECT_SECONDS` | 21,600 (six hours) |
| `LEARNING_DAILY_SECONDS` | 86,400 |
| `LEARNING_REVIEW_SECONDS` | 604,800 (weekly eligibility review) |
| `LEARNING_MIN_NEW_GAMES_NFL` / `_NBA` | 32 / 100 |
| `LEARNING_TRAINING_TIMEOUT_SECONDS` | 300, configurable 10–1,800 |
| `LEARNING_MAX_ATTEMPTS` | 3; may be tightened |
| `LEARNING_MAX_SHADOW_MODELS` | 4 per league; may be tightened |
| `LEARNING_FORWARD_MIN_GAMES` / `_WEEKS` | 100 / 10; may only be tightened |

Schedule state, first-seen data revisions, checkpoints, jobs, experiments, model
entries, decisions, shadows and reports persist in additive database tables.
No financial table schema or original account/risk row is replaced. Run exactly
one backend per account/database. The research lease is separate from the paper
lease. Duplicate workers fail ownership checks; an expired attempt cannot publish.

## Data provenance and point-in-time limits

`SportsStore` appends immutable normalized observation revisions alongside its
existing last-known records. Each revision records source, relevant event ID,
event/retrieval/available timestamps, source-release timestamp where supplied,
schema/data hash and quality status. Retrieval-only changes do not create a new
semantic data version. First-seen receipt is never backdated to a historical game.
Future source timestamps and invalid canonical identities are excluded. Conflicting
final scores are preserved and quarantined from learning rather than silently chosen.
Incomplete/future final results cannot enter a frozen training snapshot.

Ingestion commits bounded batches, allowing idempotent restart after interruption.
Existing quote/prediction/settlement archives retain their content hashes, sources,
timestamps, canonical mappings, rules and data-quality flags. Model snapshots and
training inputs are immutable; checksums are verified before loading.

Historical feature replay still uses conservative **imputed** result-release times,
as in Phase 5. Those are not proof of historical live receipt or absence of later
source revisions. Historical scores are therefore retrospective diagnostics,
never untouched forward validation. Current training snapshots use only revisions
available by their actual job cutoff. Promotion additionally requires genuinely
recorded pregame, post-registration forward pairs at a common cutoff.

Authorized public NFL/NBA schedules/results and current summaries work. Licensed
odds currently return `401 OUT_OF_USAGE_CREDITS`; SportsDataIO production injury
entitlement remains unconfirmed. No injury/lineup/QB/weather/travel/advanced-stat
effect is fabricated or trained without suitable point-in-time history. Sportsbook
prices and Kalshi prices never become independent win-model features. Restore
legitimate quota/entitlement through the providers; do not bypass restrictions.

## Bounded experiments and evaluation

Weekly eligibility checks require meaningful newly seen final games. A manual
dashboard request can evaluate an existing snapshot once. Identical dataset,
champion version/generation, configuration and code revision return the existing
job. Code changes or a different champion generation identify a new experiment.
Each league has at most one pending/running job; only one training resource slot
runs globally. Retries use persisted exponential backoff and stop at the configured
budget, including repeated graceful interruptions. Scheduler failures also back off.

The fixed experiment budget evaluates logistic regression, histogram gradient
boosting, XGBoost and an ensemble. Separate NFL/NBA configurations use 200/800-game
blocks. Three expanding train/calibration/uncertainty/test folds filter out labels
not available before the next block. Families/hyperparameters are specified before
test labels; there is no unbounded search or automatic optimization of trade frequency.
The existing past-only Elo, form, scoring, rest, schedule and opponent features are
used. Source configuration, feature list, cutoff, version and environment are retained.

Every candidate records accuracy, Brier, log loss, calibration/reliability, probability
bands/counts/intervals, season/team stability and frozen held-out predictions. A
repeated fit from the same input/configuration must reproduce final holdout
probabilities exactly. The trainer also runs existing finance/paper/drawdown/Phase 4
safety tests; their scope and source-code digest accompany the artifact. Runtime
shape, probability and conservative-interval checks run before registration.

Training uses two CPU threads, a wall timeout and a process CPU limit. Input is
bounded to 64 MiB/50,000 games; a file-size limit protects individual outputs.
Child stdout/stderr and raw provider errors are not exposed. Dataset/model integrity
or code-revision changes reject output. Attempt-specific directories fence orphan
processes. The entire verified cohort and completed-job record publish in one
transaction, after immutable files are complete. No active champion pointer changes.

Four fixed exploratory feature hypotheses investigate rest advantage, prior Elo,
recent-five form and seven-day schedule burden. Reports include sample sizes,
effect/uncertainty, held-out descriptive results, season stability, cohort error,
and Holm correction. Repeated-team dependence and retrospective release estimates
limit interpretation. Correlation is not causal or trading-profit evidence; no
pattern automatically changes a model or qualification threshold.

## Champions, shadows and approval

The authoritative champion pointer and generation live in the database. Initial
bootstrap accepts the existing trusted restored models. Subsequent challenger
training never overwrites that pointer. Legacy filesystem `*.active.json` files
remain useful for offline baseline reproduction; they are **not** the current
champion authority after registry initialization. Use `GET /api/learning` to check
the runtime champion, rather than interpreting an offline bundle verifier as deployment.
Legacy authenticated training buttons now queue challengers instead of activating them.

Viable challengers enter a bounded oldest-first shadow cohort so weekly experiments
do not repeatedly displace models before their forward window can mature. Weak
candidates are rejected. Shadow records capture champion/challenger probabilities,
conservative estimates, disagreement, identical cutoff, actual prices/depth/fees,
hypothetical eligibility and reasons. They have **no execution authority**. A data
reload after the champion cutoff causes the shadow observation to be skipped.

Forward review selects the earliest common target per game without outcome labels.
Comparable final sports scores and verified finalized exchange payouts are both
required. Future/stale predictions, registration after prediction, source conflicts,
unverified settlement and fair-price cancellations are excluded. NFL ties are not
strict wins. Four model rows on one game are not four independent game samples.

Each model gets one earliest eligible prefix containing at least 100 games and ten
week clusters. That review is frozen once eligible, rather than repeatedly tuned.
Recommendations require lower paired Brier with an entirely negative week-bootstrap
interval, lower log loss, acceptable calibration and no material season regression.
An experiment-index alpha budget `0.05 / (i * (i + 1))` tightens repeated comparisons.
Empirical bootstrap resolution and cross-week/team dependence remain limitations;
this is not a certified exact familywise error guarantee or a profit guarantee.

Manual approval is mandatory, even after recommendation. The server rechecks dataset/
prediction/artifact integrity, leakage safeguards, reproducibility, calibration,
forward improvement, runtime compatibility, code-bound paper safety and current
champion generation. Missing or failed verification retains the current champion.
Approval/rollback/rejection require the control token, explicit reason and expected
version/generation. Decisions are atomic and append audit events with token
fingerprints, never token values. Rollback only targets a previously active verified
champion. It also verifies files/runtime compatibility; failure retains the current one.

Paper execution compares model version/generation across the second quote and
checks them again under the financial transaction before filling. A promotion or
rollback during an in-flight order fences that request. Existing STOP, emergency
halt, duplicate-order, reserve, exposure, mark, fee and drawdown protections remain.
Limits stay 95% conservative probability, 2% net ROI, 70% original allocation,
30% reserve, 1% per trade, 3% event/game/team-week exposure and 5% daily drawdown.

## Dashboard and API

The AI Learning panel shows independent research ON/OFF, heartbeat, collection/
training times, next review, newly seen games, providers, failures, job totals,
champions, candidates, evidence/reasons, exploratory findings and decision history.
Approval requires review acknowledgement; missing metrics display Unavailable.
Historical diagnostic charts, fixed forward reviews, completed jobs/promotions,
shadow snapshots and model/game sample counts remain distinct. Daily checkpoints
are actual observations and can lag current totals. Existing paper performance,
weekly/monthly missing-history behavior and emergency controls remain available.

| Endpoint | Behavior |
| --- | --- |
| `GET /api/learning` | Bounded metadata/status, authoritative champions, jobs, daily/champion history, providers |
| Authenticated `POST /api/learning/control` | `{ "enabled": false }`; pauses research without altering paper authority |
| Authenticated `POST /api/learning/collect` | Authorized refresh and idempotent data checkpoint |
| Authenticated `POST /api/learning/train/NFL` or `/NBA` | One bounded manual challenger request; never activates |
| Authenticated `POST /api/learning/evaluate` | Check prospective paired evidence; never activates |
| `GET /api/learning/models/{version}` | Full archived metadata/evidence |
| Authenticated `POST /api/learning/models/{version}/decision` | `action`, `expected_champion`, `expected_generation`, `reason` |
| `GET /api/learning/shadows?limit=50` | Read-only shadow evidence; no execution endpoint |

OpenAPI documents request schemas. Existing APIs remain available. Live enable
still returns HTTP 403; no real-account/order/deposit implementation was added.

## Executed evidence and limits

All 270 backend tests and ten Chromium tests pass, with production build, Ruff,
formatting and dependency checks. Existing 219 tests remain. Controlled synthetic
cases verify scheduling, training, weak rejection, concurrent manual approval,
rollback, corruption, interruption, source conflicts and model replacement during
an in-flight order. Synthetic qualifying approvals are not actual model improvements.

The final actual run lasted **96.0 seconds**, completed three read-only NFL/NBA
cycles, trained/evaluated four NBA challengers, verified repeat-fit reproduction and
the paper-safety subset, and recorded four shadows on **one shared game**. No newly
completed games were available relative to the frozen champions; the run recorded
that fact and used an explicit bounded queue request after collection/eligibility
checks completed. Automatic new-data scheduling is verified by tests, not claimed
as exercised by that live-source window. Research timing/new-game thresholds were
accelerated only in the isolated test; execution and forward-approval floors were unchanged.

Both champions stayed unchanged. No promotion, verified improvement or paper trade
occurred. Jobs, shadows, models, OFF paper authority and halt survived restart.
All original financial rows still match the pre-Phase-6 backup. See
[validation](VALIDATION.md), [actual run](reports/phase6_continuous.json),
[challenger diagnostics](reports/phase6_challengers.json), and
[resolved initial failures](reports/phase6_initial_failures.json).

| Retained champion | Held-out games | Accuracy | Brier | Log loss |
| --- | ---: | ---: | ---: | ---: |
| NFL | 855 | 63.45% | 0.225225 | 0.641778 |
| NBA | 3,944 | 65.99% | 0.211824 | 0.611658 |

The four new NBA configurations score roughly 66.94–67.21% accuracy and
0.20925–0.21045 Brier on **different 2,400-game historical windows**. Those numbers
cannot establish improvement over the champion's different test window. Verified
forward improvements are zero; historical executable profitability is unmeasurable.

Deployment still requires a dedicated always-on host, persistent private storage,
consistent database/research backups and operator monitoring. A cloud task is not
a 24/7 server. Multiweek forward evidence, newly arriving real-result eligibility,
PostgreSQL operation, host reboot/disk-full behavior and cross-machine restoration
still require validation. Licensed odds quota and production injury/historical
feature entitlement remain blockers. No additional data or probability is invented.

## Storage, recovery and Phase 7

Back up the database **and complete research directory**, not only filesystem
model aliases. Keep independently verified hashes in trusted external private
storage. Stop the old service before migration; restore both stores/configuration
on the new host and verify `GET /api/learning`. Never deserialize unknown pickles.
Preserve original financial records/halts and wait for stale ownership leases to
expire. See [deployment guidance](../deploy/README.md).

The [snapshot manifest](reports/phase6_snapshot.json) identifies a private archive
of the **isolated demonstration account**, baseline/challenger artifacts, jobs,
data and quote evidence. It is not the original account backup. Restore only to a
new isolated directory after independent checksum verification; never overwrite
the retained account. Complete snapshot restoration is verified in a fresh local
directory/process, not on a separate cloud machine.

Phase 7 should provision the dedicated host/storage and restore licensed quota/
entitlements, accumulate preregistered untouched forward cohorts across enough
games/weeks, validate PostgreSQL/reboot/disk-full recovery, and test any genuinely
available timestamped roster/injury/lineup/weather additions with governed
experiments. Human approval remains required; economic claims need credible
out-of-sample executable evidence after costs. Live trading remains outside scope.
