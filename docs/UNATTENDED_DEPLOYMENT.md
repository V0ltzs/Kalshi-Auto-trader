# Unattended operation readiness

Current results and remaining host gates: [final milestone](FINAL_READINESS.md)
and [validation](VALIDATION.md). The earlier profile-only validation below is
historical. The daily/weekly profile is prepared, not activated on a persistent host.

Verified against remote refs: main d5c6eb5, Phase 6 8cfa74c, Phase 7 44b8ece.
Phase 6 and Phase 7 are unmerged. This follow-up branch depends on Phase 7;
no merge, reset, original-account startup or control-state modification occurred.
GitHub PR status could not be checked because api.github.com returned Forbidden.

Current runtime: only kalshi-phase7-postgres is running and reports healthy.
It is a development container, not a dedicated deployment. No backend/frontend
container is running. No reachable application health endpoint was observed on
local ports 8000, 18080 or 18707. Therefore unattended application operation is
not active and no 24/7 operation is established.

## Prepared configuration

`deploy/unattended.env.example` is an opt-in profile, with placeholders only:

- Research and challenger training enabled initially.
- Authorized collection and public-data refresh every 86,400 seconds.
- Daily research reports, weekly retraining eligibility review (604,800 seconds).
- At least 32 new completed NFL games or 100 NBA games before automatic training.
- Fixed bounded experiments, shadow evaluation and manual promotion gates.
- Persistent PostgreSQL/artifact/backup volumes, monitoring and supervised recovery
  through the existing Compose configuration.

Intervals are elapsed-time schedules, not a fixed local calendar time. Licensed
refresh may also run as required for paper-data freshness, subject to existing
provider backoff/quotas. No subscriptions or successful access are assumed.

An environment variable is only the initial default: existing persisted research
and training controls take precedence. For an existing restored database, explicitly
review GET /api/learning and use authenticated POST /api/learning/control and
POST /api/learning/training-control with enabled=true when ready. This does not
START paper trading, clear an emergency halt or promote a model. Weekly eligibility
requires meaningful new final-game data; timer expiry alone does not justify a fit.

## Required operator actions

1. Review Phase 6 and Phase 7 branch dependencies. Merge only through your explicit
   approval, or deploy a reviewed pinned Phase 7/follow-up commit. Do not deploy
   the older main while expecting Phase 7 behavior.
2. Provide an approved persistent Linux host (AMD64 or the Oracle ARM64 override) with Docker/Compose or the native
   service supervisor. No host/SSH/cloud identity was configured for this task.
3. Copy the unattended profile outside Git into a private runtime file. Supply a
   new strong control token, separate PostgreSQL app/admin password files, and the
   correct app-role DATABASE_URL. Preserve existing financial records and halts.
4. Restore the matching trusted DB and complete model/research directory using
   docs/BACKUP_RESTORE.md into new targets. Verify model hashes and champion
   versions before starting workers. Keep the old service stopped to avoid two
   owners. Never replace missing models automatically or initialize over old data.
5. Configure the private file selectors documented in deploy/README.md, then run
   compose config --quiet, build, and up -d using deploy/compose.yaml. Do not print
   expanded configuration containing credentials. Keep ingress private or use
   reviewed authenticated HTTPS; DB/backend ports remain private.
6. Verify /api/operations, /api/learning and /api/bot: DB connected, workers alive,
   champions loaded, research/training intended states, PAPER OFF, emergency halt
   retained, live disabled. Inspect provider freshness and real prediction counts.
7. Configure an external daily backup schedule: graceful backend stop, backup via
   the existing recovery command, restart. Native service/timer templates exist;
   Compose alone does not schedule backups. Allow the maintenance gap, verify an
   isolated restoration, and copy backups/checksums to private off-host storage.
8. Restore legitimate Odds API quota and confirm SportsDataIO nonscrambled production
   and historical injury entitlement. Existing bindings previously existed, but
   quota/entitlement were blocked; credentials alone do not establish access.
9. Observe real coverage, ingestion failures, disk growth, queue/backoff and future
   outcome resolution. Verify 7/14/30-day windows before uptime claims. Promotion
   remains manual and additionally requires the preregistered primary/final forward
   cohorts and all Phase 6 integrity/runtime/safety checks.

Paper trading remains optional and OFF on restart. Never reset its halt as a setup
step. All 95% conservative-probability, 2% net ROI, 70% allocation, 30% reserve,
trade/event/correlation/drawdown limits remain unchanged. No real-money path exists.
No new forecasts, outcomes, model improvements or profitability are claimed here.

## Validation in this follow-up

The profile was parsed through the actual Settings model and its daily/weekly
intervals, enabled initial learning/training flags and unchanged 32/100 new-game
minimums were asserted successfully. Git whitespace checks passed. No persisted
account or worker control was changed. The selected scheduling/recovery regression
suite did not complete or emit a result during the bounded attempts in this
session and was interrupted; no passing test count is claimed for this follow-up.
Phase 7's previously recorded 324/13 results remain historical evidence, not a
new run. Repeat the selected tests with bounded BLAS threads on the intended host.

For the opt-in Oracle Ampere A1 ARM64 profile and private SSH-only access, see
[Oracle Ubuntu deployment](ORACLE_ARM64.md). Native ARM64 acceptance is required before operation.

## Current control and backup hardening

Administrative mutation requests share a bounded 60-per-minute process-local
limit; failed authentication has a separate 20-per-minute limit. Responses include
429/Retry-After. Valid authenticated emergency STOP, scanner STOP and explicit
paper/research/training OFF bypass mutation throttling. Authentication remains
required. GET status polling is unaffected. Deployment uses one backend process.
A replaced backend may issue global STOP without taking ownership; only the
current owner can START. STOP cancels pending requests and preserves the halt.

The optional backup timer reads `/etc/kalshi-paper/backup.env`. Exports require an
existing absolute mode-0700 directory; configure an existing private off-host mount
only after verifying its identity and availability. A local folder is not off-host
recovery. `KALSHI_BACKUP_EXPORT_DIRECTORY` defaults empty, so no transfer occurs.
`KALSHI_BACKUP_PRUNE_VERIFIED` defaults false. If explicitly true, the existing
recovery CLI applies BACKUP_RETENTION only to backups already verified by restore,
keeping at least two. No financial/model/journal records are pruned. Verify copied
manifests and perform an independent restoration. No timer, export or pruning was
activated during this milestone.
