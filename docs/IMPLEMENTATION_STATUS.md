# Implementation status

Current milestone: [final readiness](FINAL_READINESS.md). Phase 6/7 and ARM64
preparation are consolidated on `final-predeployment-readiness` for review.
The latest validation supersedes historical counts below. Production remains
unstarted; all trusted models, original records and halts remain intact.
Administrative rate limits preserve authenticated STOP/OFF access, and a replaced
controller can STOP the current owner while START remains ownership-fenced.
Vite is patched to 6.4.6. Optional private backup export and verified-only pruning
are prepared but not activated. See [validation](VALIDATION.md).

Phase 1–3 functionality remains implemented: FastAPI, React, read-only Kalshi
scanning, Decimal fees/EV, fixed virtual allocation/reserve, paper ledger,
correlated exposure and executable-liquidation drawdown protection, actual NFL/NBA
data adapters, independent calibrated model training, licensed consensus,
high-probability evaluation and evidence-checked historical replay.
[PHASE_2_3.md](PHASE_2_3.md) and [RESEARCH_EXECUTION.md](RESEARCH_EXECUTION.md)
preserve those designs and earlier validation results.

The autonomous paper extension is implemented and tested. [PHASE_4.md](PHASE_4.md)
documents server-owned ON/OFF authority, emergency STOP, background analysis and
maintenance, heartbeat/lease ownership, restart-OFF fencing, duplicate protection,
second-book IOC execution, quote/equity recording, verified settlement outcomes,
observed performance, charts, watchlists and browser controls. Existing manual
research, explicit model-training and paper-experiment APIs remain available.
Phase 4 contained 167 backend and five browser tests. Phase 5 preserves them and
passes **219 backend and seven browser tests**; see [PHASE_5.md](PHASE_5.md).

The retained development account's emergency halt remains set, with $1,000 cash,
$700 allocation, $300 protected reserve and zero trades. The isolated real-data
run left it unchanged. Live execution remains absent. Original thresholds and
ceilings remain: conservative probability >=95%, net expected ROI >=2%, allocation
<=70%, reserve >=30%, trade <=1%, event/correlated group <=3%, with new fills
halted at a 5% daily high-water drawdown (or a tighter configured threshold).
Limits can be tightened but not relaxed past these bounds.

Phase 5 reproduced versioned independent ensembles from genuine normalized
results and added trusted export/restore, frozen-input reproduction, nested
chronological candidate comparison and a promotion guard. Both candidates failed
to establish improvement, so established ensembles remain active. All held-out
prediction bytes reproduced in fresh processes; the unavailable original binaries
were not recovered. The Phase 5 workers did not retrain. Current Phase 6 research schedules bounded
challengers only after eligibility; no worker automatically promotes a champion
or substitutes market prices for independent probabilities.

The Odds API index returns 200 but NFL/NBA odds return `401 OUT_OF_USAGE_CREDITS`.
SportsDataIO Teams/Players return 200, but production/historical point-in-time
entitlement is unconfirmed; diagnostic rows are not ingested as injuries.
Public ingestion works. Current consensus and production injury completeness
remain unavailable. Binding presence and general calibration are insufficient
for trade readiness.

Observation-only central-probability filters (85/90/95%) and 7/14/30-day research
reports retain predictions, versions, quotes, costs/rejections, worker incidents
and verified forward outcomes independently of browser state. They cannot lower
the conservative execution gate. Model comparisons, calibration/sample charts,
provider readiness and unavailable historical ROI appear in the dashboard.

The retained real-data run lasted 66.7 seconds with two cycles, eight quote
snapshots and 16 independent side forecasts using clean-restored models in an
isolated halted account. It placed zero trades and left all original financial
rows unchanged. Twelve actual-recorded latency/depth replay scenarios filled
zero trades. Both leagues have zero conservative-95% held-out qualifiers;
historical executable ROI remains unmeasurable. No 7/14/30-day period has elapsed.

Remaining research includes verified cross-venue settlement equivalence, deeper
correlation/diversification models, separately validated advanced-stat/injury/
weather/lineup features, optional notifications and governed model improvement.
Broader timestamp-correct historical depth/features, fee documents and enough
qualifying out-of-sample executions are still required for economic claims.
Candles cannot replace missing depth. No profitability claim is supported.

A single-process systemd deployment template is provided; it is not installed.
Dedicated-host deployment, versioned production migrations, PostgreSQL testing,
multi-user authentication, streaming, long-term load/disk-full behavior, and
24/7 uptime remain unvalidated. Real-money trading is not implemented and must
not be enabled as part of this work.

[VALIDATION.md](VALIDATION.md) records current evidence and resolved failures.
[PROJECT_SPECIFICATIONS.md](PROJECT_SPECIFICATIONS.md) remains unchanged.

## Phase 6

The latest main was verified to contain Phase 5 via merge PR #2 (`d5c6eb5`) before development began on `phase6-autonomous-learning`. The autonomous research layer is implemented: immutable data revisions/checkpoints, separate research control/lease, durable idempotent bounded training jobs, fixed candidate experiments, pattern reports, shadow predictions, prospective paired evaluation and authenticated atomic manual approval/rollback. Champion version/generation is fenced again before financial fills. No research operation activates a model or clears a paper halt automatically.

The AI Learning dashboard exposes status, jobs, provider failures, champion/challenger scores, uncertainty/evidence, exploratory findings, manual decisions and separate historical/forward/throughput charts. Missing metrics remain unavailable. All original tests remain; **270 backend and ten browser tests pass**, together with build/lint/format/dependency checks.

The final actual isolated run lasted 96.0 seconds, completed three scan cycles, evaluated four NBA configurations with reproducibility and paper-safety checks, and recorded four shadows on one game. Current sources contained no newly finalized results relative to baseline, so the run used a manual bounded queue request; automatic eligibility/triggering is verified by synthetic scheduler tests. Champions, original financial rows and emergency halt stayed unchanged; no model promotion or trade occurred. Initial timestamp parsing and smoke-harness readiness errors are documented and fixed.

Champions retain NFL 63.45% accuracy/Brier 0.225225 and NBA 65.99%/0.211824. Verified improvements remain zero. Licensed odds quota, production injury entitlement, genuinely new-result scheduling in a live-source window, sufficient forward games/weeks, dedicated-host durability/uptime and PostgreSQL testing remain unresolved. No executable profitability is measurable. [PHASE_6.md](PHASE_6.md) documents methodology, API/storage/governance and Phase 7 requirements.

## Phase 7

Durable migrations, immutable prospective ledger/protocols, separate training control, PostgreSQL copy/backup/restore, operational monitoring, disk guard and halt-preserving worker supervision are implemented. 324 backend and 13 browser tests pass; build/lint/format/dependency checks pass. Final native real-data validation recorded 12 predictions on two games, zero resolved outcomes, and verified supervised DB recovery plus 37-table/96-artifact restoration. Both container images build, but final stack startup was blocked by a new Docker socket permission restriction. Dedicated deployment and sufficient forward evidence remain outstanding. No champion promotion, original financial modification or live execution occurred. See PHASE_7.md and VALIDATION.md.
