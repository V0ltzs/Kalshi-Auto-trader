# Implementation status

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
The final suite contains 167 backend and five browser tests.

The retained development account's emergency halt remains set, with $1,000 cash,
$700 allocation, $300 protected reserve and zero trades. The isolated real-data
run left it unchanged. Live execution remains absent. Original thresholds and
ceilings remain: conservative probability >=95%, net expected ROI >=2%, allocation
<=70%, reserve >=30%, trade <=1%, event/correlated group <=3%, with new fills
halted at a 5% daily high-water drawdown (or a tighter configured threshold).
Limits can be tightened but not relaxed past these bounds.

Current access differs from earlier historical verification: The Odds API returned
HTTP 401 on October 27 despite configured bindings. SportsDataIO production
entitlement remains unconfirmed; injuries and current consensus are unavailable.
Public NFL/NBA data ingestion works. Model binaries were absent in the restored
snapshot; existing ingestion/training commands remain available, but this phase
performed no automatic retraining and uses no market-price forecast fallback.
Earlier held-out reports do not establish current runtime model readiness.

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
