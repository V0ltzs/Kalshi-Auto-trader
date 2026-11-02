# Local readiness review

Repository validation passed on AMD64; deployment remains postponed and unverified.
No production code fix was needed. This branch adds only an offline synthetic
validation harness and its report/evidence. No merge, cloud resource, original
account startup, paper activation, halt reset or trusted model promotion occurred.

## Dependencies and review

Verified current remote heads and matching local branches:

| Branch | Commit | Dependency |
| --- | --- | --- |
| main | d5c6eb5 | Phase 5 baseline |
| phase6-autonomous-learning | 8cfa74c | contains main |
| phase7-forward-validation | 44b8ece | contains Phase 6 |
| phase7-unattended-readiness | c7376b0 | contains Phase 7 |
| phase7-oracle-arm64 | 19ab7eb | contains unattended-readiness |

Each is an ancestor of the next: the dependencies form a linear chain, so there
are no merge conflicts among these checked refs. All later work remains outside
main. No merge or worktree overwrite was performed. Reviewed the combined
110-file change scope, emphasizing additive/checksummed migrations, immutable
forward evidence, transaction/risk boundaries, job fencing/deduplication, manual
promotion gates, supervision, backups, private ingress/secrets and architecture
pins. Existing backend test files are retained; correlation/drawdown tests and
trading thresholds were not weakened. 

## Fresh validation

- **328 backend tests passed**, zero failed/skipped, 38.10 seconds, including real
  isolated PostgreSQL schema/restore cases. Existing Starlette/httpx deprecation
  warning remains.
- **13 browser tests passed**, 12.0 seconds, using a new synthetic account with
  background workers disabled. Browser promotion interactions use synthetic/mock
  fixtures; no trusted registry is changed.
- React/TypeScript/Vite build passed (620 modules); Ruff lint/format (106 files),
  Prettier, pip dependency check and Git whitespace/conflict-marker checks passed.
- Both trusted NFL/NBA champion artifact hashes match committed Phase 5 evidence;
  metadata hashes match committed Phase 6 evidence. Frozen training inputs and
  out-of-sample files passed SHA256 checks and runtime predictions/intervals loaded.
  The Phase 5 model bundle and Phase 6 isolated snapshot archive checksums passed.
- The retained Phase 7 demonstration backup's independently recorded manifest
  SHA256 `a9642ceb5104b82b2187563e5f831ce619112b8d7dbc063c29ae9ba06bca0b91`
  matched, as did its dump and every research file. A **copy** restored successfully
  into a new disposable PostgreSQL database: **37 tables / 96 artifacts**. Restored
  app checks confirmed champions unchanged, halt retained, PAPER OFF, live disabled
  and background workers disabled. The test DB was removed; original backup untouched.
- Before/after fingerprints match for **all 18 original DB tables and all 34 original
  model files**. The original account was read only, never started or migrated.
  It still has the older schema without a Phase 6 champion registry; the new-target
  migration/recovery procedure must be used when its owner approves deployment.

## Isolated synthetic autonomous workflow

```sh
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  .venv/bin/python scripts/simulate_research.py --directory /PRIVATE/NEW-synthetic-check
```

The required directory must not exist. All data/models are labeled synthetic and
must never be deployed. No provider or order client is used. The run trained
separate synthetic baseline models and used the real scheduler/training subprocess,
registry, forward evaluator and API against a new SQLite account.

It passed in **30.41 seconds**, advancing a controlled clock through **15 virtual
days**. This is not an elapsed multiweek uptime test. It verified:

- Daily collection and duplicate-tick suppression; daily collection did not bypass
  weekly eligibility. **31 NFL / 99 NBA** new completed games were rejected;
  unchanged **32 NFL / 100 NBA** floors triggered two bounded experiments.
- Eight challengers registered, eight same-cutoff shadow records and eight forward
  protocols. All ten captured prediction rows remained explicitly synthetic; zero
  genuine forward rows were produced. Every forward review remained **insufficient_evidence**; synthetic
  predictions do not qualify as genuine forward validation.
- Manual approval authentication returned **401** without a token and **409** with
  insufficient evidence. No successful promotion occurred.
- Simulated crashed-job lease expiry reissued a fresh token and rejected stale
  output. Research/training pauses, champions, halt and PAPER OFF survived restart.
- **Zero provider requests, paper trades or promotions**. 95% conservative
  probability, 2% net ROI, 70% allocation/30% reserve and other risk limits retained.

The first synthetic attempt stalled in the restricted sandbox and was terminated;
the bounded isolated rerun with local event-loop/subprocess access passed. No test
or safeguard was disabled. Existing synthetic trainer safety tests ran inside both
experiment jobs. No original artifact was used as synthetic training output.

## Remaining deployment blockers

1. Oracle account/host and SSH access are postponed. Free-tier eligibility, capacity
   and zero-cost resource estimates remain unconfirmed. No cloud resources created.
2. Native A1 ARM64 builds, library imports/linkage, champion numerical parity,
   regression/browser runs and restore/reboot behavior remain untested. Prior
   ARM64 checks establish manifest/wheel availability, not native execution.
3. Choose the approved source account/snapshot and migrate only to new targets.
   The tested retained Phase 7 snapshot is a demonstration account, not the original
   financial account. Preserve private DB/artifacts/config and independent hashes.
4. Actual host monitoring, daily backup timer, off-host backup destination and
   independent disaster recovery remain unconfigured/unverified. Source history is
   append-only; monitor disk growth. No 24/7 availability is established.
5. Authorized sportsbook odds quota and production injury/data entitlement require
   fresh verification. This run made no provider requests and did not invent missing
   statistics or injuries. No credential values are included in reports.
6. Genuine preregistered forward cohorts and high-confidence calibration remain
   insufficient. Synthetic experiments support lifecycle correctness only; no
   profitability or improvement after transaction costs is established.

When approved, follow [Oracle deployment](ORACLE_ARM64.md) and
[backup/restore](BACKUP_RESTORE.md). Manual promotion, halt reset and paper START
remain separate owner decisions. Machine-readable results and trusted hashes:
[local readiness evidence](reports/local_readiness.json).
