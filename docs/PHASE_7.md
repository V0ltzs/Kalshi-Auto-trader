# Production preparation and prospective evidence

Phase 7 starts at verified Phase 6 `8cfa74c05886672eef65bf8be81b2ca29f9f43e6`
on `phase7-forward-validation`. At the start, main remained `d5c6eb5`; Phase 6
was unmerged. GitHub API access was blocked. No returned pull ref matched Phase 6.
This branch includes and depends on Phase 6; do not silently present it as an
independent change against older main. No automatic merge is authorized.

Baseline checks independently passed 270 backend and ten browser tests. Trusted
models and the prior evidence were inspected before changes. The original
financial database was backed up separately, and the master specification remains
unchanged. See [the request](PHASE_7_SPECIFICATIONS.md), [prior validation](VALIDATION_PHASE6.md),
and [current validation](VALIDATION.md).

## Deployment and storage

The prepared Linux/amd64 Compose configuration runs PostgreSQL 17, one FastAPI
backend with independent research/paper workers, and a production React build
served by nginx. Base images are pinned by digest; Python/npm dependencies are
locked. Backend state/artifacts, DB and backups have separate named volumes.
The app runs without root, with a read-only image, resource limits and no public
DB/backend ports. The frontend binds to host loopback. Use an SSH tunnel or a
reviewed private authenticated HTTPS ingress; do not publish the loopback service
directly to the Internet. No dedicated production host is provisioned by this task.

PostgreSQL initializes a separate `kalshi` app role, without superuser, role-creation
or DB-creation privileges. The role owns its DB and has lock/statement/idle-transaction
timeouts. Admin credentials belong only to the DB container/operator, not the app.
Private file selectors and control/provider credentials stay outside Git/build
contexts/frontend bundles. Managed builds use a read-only CA secret; TLS checks
remain enabled. See [deployment](../deploy/README.md).

Two checksummed additive revisions adopt/create the Phase 6 schema and add
prospective/operational tables. Migrations serialize with an advisory lock (or
SQLite immediate transaction), validate existing keys/columns/types and refuse
unknown/changed/out-of-order history. A failed DDL transaction rolls back. There
is no destructive downgrade/reset path. Runtime construction verifies migrations;
production startup also explicitly requires PostgreSQL. SQLite remains supported
for existing development workflows. The original financial records were not
converted or rewritten; the actual PostgreSQL copy used a halted demonstration DB.

Research metadata and financial mutations use distinct serialized transactions.
The research advisory lock also fences initialization before its singleton row
exists. Existing financial locking, idempotent fills/settlements, order generations,
reserve/exposure limits and STOP/emergency controls remain unchanged.

## Worker authority and recovery

Research enabled, training enabled, paper enabled, emergency halt, DB connectivity,
provider readiness and model readiness are separate signals. A persisted training
pause prevents new claims inside the queue's serialized transaction; an existing
job may finish its checkpoint. Research collection/reporting can continue. New
training also needs at least 1 GiB free artifact storage, configurable only upward.
Resource budgets/timeouts/three-attempt backoff and meaningful-new-game requirements
remain. A timer alone does not authorize another fit.

Paper always boots OFF and no research action clears a halt. A deployment watchdog
detects a lost research worker or paper heartbeat. It first blocks execution in
memory, waits for DB recovery if necessary, persists the halt and OFF state, then
requests graceful process shutdown. The configured container/systemd supervisor
restarts it. This prevents an in-memory emergency latch from disappearing during
a DB outage. An intentional research pause is not a lost worker.

`WORKER_SUPERVISION_ENABLED` defaults false for unsupervised development and is
enabled by deployment templates. Its production poll defaults to 15 seconds.
The actual isolated recovery test accelerates it to two seconds. Ordinary shutdown
cancels the watchdog first, drains owned work and releases leases. Only one backend
may own an account; a replacement waits for stale ownership rather than taking over
active work. External supervisor restart does not grant paper authority or promotion.

## Immutable forward ledger

The scanner records actual pregame model predictions only after unambiguous game/
winner-rule matching, a loaded current champion generation, a valid same-cutoff
forecast, and artifact/feature provenance. It stores event/start, issue/cutoff/load
times, model/artifact/configuration hashes, feature names/values, data version,
raw/calibrated/conservative probabilities and uncertainty, current executable
book/fees and the meaning of the recorded market price. The YES ask is not described
as a fair win probability or used as an independent model feature.

Each model/target/game/generation/cohort retains its earliest prediction. Repeated
books remain in the existing archive. A changed shadow roster creates another
cohort; repeated/complementary records remain dependent. Evaluation chooses one
earliest common target per canonical game before inspecting labels. DB triggers
reject UPDATE/DELETE on predictions, outcome/correction events, protocols, frozen
reviews and maintenance audit. Invalidation requires authenticated reason/actor and
appends a separate event. A past probability is never recomputed as a new pregame
observation. Synthetic fixture sources/models are labeled separately and excluded
from genuine counters and formal forward comparisons.

Resolution rotates bounded audits and requires authorized final sports scores,
available receipt/release times, matching event/start/teams, unchanged contract
rules and a verified comparable finalized exchange payout. Incomplete, malformed,
future or conflicting evidence does not produce an assumed outcome. NFL ties are
not strict wins; unrelated fair-price cancellation is not a binary label. Results
append idempotent events. Later score conflicts invalidate eligibility without
erasing the prediction or prior result. No paper settlement is created by this ledger.

## Predeclared comparison method

Every eligible challenger gets an immutable protocol against the current champion
generation, registered before its formal window. Defaults are:

| Window | Minimum games | Minimum calendar-week clusters |
| --- | ---: | ---: |
| Primary cohort | 400 | 20 |
| Later final holdout | 200 | 10 disjoint later weeks |

Four hundred independent binary observations give roughly ±4.9 percentage points
worst-case nominal accuracy precision, versus about ±9.8 at 100. These are floors,
not a power guarantee; recurring teams and week dependence widen uncertainty. NFL
may require multiple seasons. They do not establish a calibrated 95% tail. Tail
bins, exact nominal intervals, dependence limitations and missing data stay explicit.

Cohorts are selected from issued predictions **without skipping unresolved early
games**. The final period stays separate and its scores remain unavailable until
the entire fixed primary/final prefix resolves. Immutable model versions cannot
be tuned against these same samples. A new experiment requires a new future
protocol/window, rather than relabeling a used test set independent.

Reports include accuracy, Brier, log loss, calibration, bands/sample counts and
intervals, season results, provisional-input and unresolved-outcome rates. Paired
Brier uncertainty uses calendar-week bootstrap widened by a cluster-sandwich/
Student-t interval. Family-index alpha spending `0.05 / (i*(i+1))` and splitting
the budget across primary/final comparisons address repeated experiments. These
methods remain approximate under cross-week/team dependence; no exact familywise
error guarantee or economic guarantee is claimed.

Possible outcomes are **insufficient evidence**, **no statistically convincing
difference**, **challenger regression**, and **improvement supported**. Improvement
requires negative paired Brier intervals in both windows, better log loss,
acceptable calibration and no critical season regression. Frozen reviews retain
sample hashes. Later audited invalidations/source conflicts suspend approval while
retaining the original review. An invalid early sample is not selectively replaced
by a favorable later result; a new governed window may be necessary.

The application promotion API adds this primary/final gate to all Phase 6 checks:
trusted/reproducible artifacts, chronology, runtime compatibility, current code-bound
paper safety, expected champion/generation, authentication and explicit reason.
Manual approval is always required. Rollback still targets only a verified previous
champion. Deployment, restart, training and recommendations never activate a model.
No actual promotion or rollback was performed during Phase 7 validation.

## Operations dashboard and API

The Operations panel shows DB backend/connectivity/query latency, separate worker
heartbeats/states, ingestion, training queue, provider freshness/quota/backoff,
champion versions/readiness, genuine/unresolved/resolved predictions, comparison
status, backup/restore evidence, memory, free disk and observed timings. Missing
signals remain Unavailable. Cached health is cleared after failed polling. Warnings
and critical failures have distinct actions; no URL/credential-bearing exception
is returned. Model readiness reads the forecasting lock, avoiding a false missing
model report during a legitimate reload.

| API | Authority |
| --- | --- |
| `GET /api/operations` | Read-only sanitized operational snapshot; outage returns critical with unavailable dependent signals |
| `GET /api/forward?limit=50` | Bounded ledger records/counters and formal comparison summaries |
| Authenticated `POST /api/forward/evaluate` | Reconcile/evaluate evidence; no model activation |
| Authenticated `POST /api/forward/{id}/invalidate` | Append reason/actor; cannot overwrite probability |
| Authenticated `POST /api/learning/training-control` | Persist training ON/OFF independently of research/paper |

Existing health, portfolio, model/research, paper START/STOP, emergency halt,
performance and trading APIs remain. Live enable still returns 403; live order,
deposit, withdrawal and real-account management implementations remain absent.

Licensed-provider health records safe HTTP/quota fields and persisted retry times.
Numeric and HTTP-date Retry-After values are honored, including delays longer than
a day. Exhaustion/entitlement failures back off; successful last-credit consumption
also prevents immediate polling. These are application retry deadlines, not invented
provider reset times. Costs are provider credit units, not an assumed dollar price.
See [provider readiness](PROVIDER_CONFIGURATION.md).

## Executed evidence and remaining work

The full backend, PostgreSQL, browser, build, lint/format/dependency/security checks,
actual bounded data/restart/restore runs and any initial failures are recorded in
[validation](VALIDATION.md) and its linked machine-readable reports. Both champions
retain the Phase 5 metrics: NFL 855 games/63.45%/Brier 0.225225/log loss 0.641778;
NBA 3,944/65.99%/0.211824/0.611658. Conservative-95% qualifiers remain zero.
Neither historical window comparison nor the tiny unresolved forward sample supports
a verified improvement, positive expectancy or profitability claim.

The environment has configured provider bindings but no dedicated-host access.
Licensed odds quota and production/historical injury entitlement remain blocked.
Public schedules/results and read-only Kalshi books work. Missing injuries/lineups/
weather/statistics/odds are not invented. Backup and restoration are tested on this
development host, not an independent new machine or off-host disaster scenario.

Initial local builds exposed managed VFS cache amplification and exhausted the
32 GB development filesystem. A verification backup failed safely; original
financial fingerprints stayed unchanged. Only owned unused build cache/obsolete
images were removed, with no volume/data deletion. Dependency installation and
packaging now share one Docker layer, disk capacity is monitored, and new training
claims stop below the safety floor. This is not certification of production
disk-full/reboot behavior. Build on a separate builder, monitor persistent storage
and keep verified off-host backups.

To begin sustained validation: review the dependent branches, provision a dedicated
supervised private host, restore matching trusted DB/artifacts, verify halts and
PAPER OFF, restore legitimate quota/entitlements, enable normal recording/research
under monitoring, and accumulate genuinely issued and resolved future observations.
Only enable bounded training intentionally; never lower risk or evidence floors.
Track 7/14/30-day coverage honestly and continue until the predeclared game/week
requirements resolve. Multiweek uptime, independent-host restoration, real-world
latency/load and season generalization remain unproven. No live trading is in scope.
