# Oracle ARM64 preparation: validation evidence

Prepared from `phase7-unattended-readiness` c7376b0 on the new
`phase7-oracle-arm64` branch. No merge, Oracle provisioning, production startup,
paper START, halt reset or model promotion occurred. Local executor is x86_64.
Remote dependencies checked: main d5c6eb5, Phase 6 8cfa74c, Phase 7 44b8ece,
unattended c7376b0. These are still separate branches; do not deploy main expecting
Phase 7 functionality.

## Completed checks

- Full backend: **328 passed, zero failed/skipped**, 38.15 seconds. Includes real
  PostgreSQL integration/recovery variants against the existing development test
  container with randomly isolated schemas/databases, all 324 previous tests,
  one numerical portability test and three backup failure/restart tests.
- Browser: **13 passed**, 12.4 seconds; isolated `/tmp/oracle-ui.db` and explicitly
  synthetic `/tmp/oracle-ui-research`, workers disabled. Original account unused.
- React/TypeScript/Vite production build: passed, 620 modules.
- Ruff lint and formatting: passed, 105 Python files. Frontend Prettier: passed.
  `pip check`: no broken requirements. Shell syntax and Git whitespace: passed.
- All four unchanged pinned OCI image indexes (PostgreSQL 17, Python 3.12,
  Node 22, nginx) contain linux/arm64 manifests.
- Docker BuildKit **check-only** for both Dockerfiles targeting linux/arm64:
  passed without warnings. This does not execute build steps or run images.
- Downloaded **39 pinned ARM64/universal wheels**, including numpy, scipy,
  scikit-learn, XGBoost, pyarrow, psycopg-binary, pydantic-core and Ruff. Checked
  their active Requires-Dist constraints for Linux/aarch64/Python 3.12; dependency
  metadata closure passed. Downloads are not installation/import validation.
- XGBoost's Linux metadata requires NCCL on ARM64 as well as AMD64. Initial
  unmodified lock download failed because NCCL 2.32.3 lacks an ARM64 wheel.
  Added an ARM64-only 2.27.7 pin; downloaded and verified closure. AMD64 retains
  2.32.3. CPU estimator configuration and all model-library versions are unchanged.
- Parsed combined Oracle Compose configuration: all services ARM64, 2.0 total CPU
  caps, only frontend loopback ingress, no DB/backend published ports. No services
  were started. Daily 86400-second collection/public refresh, weekly 604800-second
  review and 32 NFL/100 NBA new-completed-game floors parsed through actual Settings.
- Read-only numerical reference and same-architecture verification passed for both
  existing champions. Artifact/metadata hashes validated; no training/serialization
  or registry mutation. This is **AMD64-to-AMD64**, not cross-architecture evidence.
- Original `paper_account`, `paper_trades` and `risk_policy` rows exactly match the
  retained pre-Phase-7 backup: cash 1000, allocation 700, reserve 300, halt retained,
  zero original trades. No original financial database migration/startup occurred.
- systemd unit syntax passed with checkout-path substitution and a non-running
  Docker dependency stub. Docker/systemd is not installed as a host service here;
  units/timer were not installed or run. Backup wrapper behavior tested with fake
  Compose: success/failure propagation, only previously-running backend restarted.

## Failed/interrupted attempts and limitations

The first sandboxed regression invocation stalled without results and was stopped.
With local socket access, the next invocation finished 322 passed / 2 failed because
matching pg_dump/pg_restore test clients were not selected. Re-running with the
existing version-matched container client bridge passed all 325 then-present tests;
final expanded suite passed 328. No tests removed or safety assertions disabled.
The sole final backend warning is the existing upstream Starlette/httpx TestClient
deprecation. Unmodified systemd verification encountered sandbox SO_PASSCRED denial,
then a missing docker.service in this development container; the substituted syntax
check is not evidence of a working host timer.

No native ARM64 build, import, prediction, training, PostgreSQL restoration,
Chromium session, reboot, restart recovery, scheduled backup or sustained uptime
was executed. No emulator was installed and no Oracle host identity was available.
NCCL wheel metadata compatibility is not proof of native dynamic linkage. Follow
[the host acceptance guide](ORACLE_ARM64.md) before running the service. Record
native library imports, pg_dump/restore linkage, cross-architecture probe hashes,
trusted new-target restoration, isolated regression results and reboot evidence.
Queued training must remain gated by meaningful data/manual promotion; numerical
parity does not renew old code-bound training approval evidence.

Provider keys may be configured in development, but no fresh provider entitlement
or quota test was run for this deployment preparation. Prior odds quota exhaustion
and unconfirmed production injury entitlement remain unresolved until verified.
No resource was purchased, free-tier entitlement confirmed, off-host backup
provisioned or 24/7 operation established. There is no profitability evidence from
these infrastructure checks.

Local private validation logs (not required for host operation):
`/tmp/oracle-backend-tests-final.log`, `/tmp/oracle-browser-tests.log`,
`/tmp/oracle-wheels.log`, `/tmp/oracle-nccl.log`,
`/tmp/oracle-docker-check-backend.log`, `/tmp/oracle-docker-check-frontend.log`.
The temporary champion numerical reference is private and not committed.
