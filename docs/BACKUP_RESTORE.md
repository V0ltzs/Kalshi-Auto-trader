# Database and research recovery runbook

All commands preserve the source account. Never reset a halt, auto-start paper
authority, force-push, overwrite a trusted artifact, or use an untrusted pickle.
The original account backup and the isolated Phase 7 demonstration are distinct.

## Consistent stopped-service backup

Pause training via authenticated `POST /api/learning/training-control` and stop
the single backend gracefully. Paper START/STOP is separate from research control.
Preserve research's existing ON/OFF state. A backup refuses active paper/research
leases, enabled paper authority and active training attempts. Stop the entire
service process group; do not leave an orphan training process.

For the prepared Compose deployment, use the same private configuration selectors
and project name for every command:

```sh
docker compose -f deploy/compose.yaml stop backend
docker compose -f deploy/compose.yaml run --rm --no-deps backend python scripts/recovery.py backup
docker compose -f deploy/compose.yaml up -d backend
```

This creates a maintenance gap. It does not prove uninterrupted uptime. Restart
boots PAPER OFF, retains the account halt, and does not promote models.
For a native installation use the matching PostgreSQL major-version clients:

```sh
.venv/bin/python scripts/recovery.py backup --directory /private/backups/kalshi
```

The backup uses `pg_dump` custom format (or SQLite's backup API for a development
account), the complete private research directory, SHA-256 for every artifact,
and ordered per-table row fingerprints. Source DB/artifacts are checked again
after copying. No `.env` or credential-like artifact files are accepted. File
permissions are private. A new manifest appears only after all copies verify;
incomplete directories remain for diagnosis and are not eligible for pruning.
Keep the printed manifest SHA-256 independently in trusted private storage.

`BACKUP_RETENTION` defaults to seven, with a floor of two. Pruning is **opt-in**
with `--prune` and only removes older backups already marked successfully
restored. Unverified or incomplete backups are retained even above the target.
This policy prevents an untested new backup from deleting the last recovery copy.
No model, journal, financial row, prediction or audit history is pruned.

Copy verified backups and trusted checksums off-host to private durable storage.
Neither the workspace nor a named Docker volume is an independent disaster
recovery location. No remote object store or production backup host is provisioned.

## Isolated restoration

Have an operator create a **new empty database** owned by the intended app role.
Protect its URL in a private file; never put passwords into CLI arguments or
source code. Use an artifact directory that does not exist. PostgreSQL-to-SQLite
conversion is not restoration; restore to the same database backend first.

```sh
.venv/bin/python scripts/recovery.py restore \
  --directory /private/backups/kalshi/phase7-backup-ID \
  --sha256 INDEPENDENTLY_RETAINED_MANIFEST_SHA256 \
  --target-url-file /private/new-target-url \
  --target-research /private/new-target-research
```

Restoration checks the trusted manifest, DB dump and every artifact before loading.
It refuses an existing SQLite file, nonempty PostgreSQL DB or existing artifact
directory. PostgreSQL restoration is one transaction. Every restored table's
ordered row fingerprint must match the snapshot before any recovery audit is added.
Registered model metadata/artifact hashes and runtime compatibility are checked.
Paper authority must be OFF; its existing emergency halt is never cleared.

Queued inputs are relocated to the new research root only after checksum
verification, with an appended audit entry. The queued job remains queued; this
does not claim it trained successfully. Historical job attempts and prediction
payloads are never rewritten. Financial table fingerprints stay unchanged.
The restoration is recorded in the new target and the backup's restoration marker.

Start the restored backend initially with `BACKGROUND_WORKERS_ENABLED=false`.
Verify `/api/operations`, `/api/learning`, portfolio/risk records, champion versions
and hashes, ledger counts, queued inputs and halt. A new control token belongs in
private configuration, not the backup. Stop the old host before enabling workers
on the restored host. Never run divergent replicas of one account. Enable normal
workers under the documented supervisor, retain PAPER OFF, and verify provider
freshness and future prediction recording before any explicit paper START.

## Moving an existing SQLite account to PostgreSQL

First stop the original service and preserve its SQLite backup and complete
research tree. The copy command opens the source SQLite DB read-only. Have an
operator provision a new empty PostgreSQL database and a new artifact path:

```sh
.venv/bin/python scripts/recovery.py copy-sqlite \
  --source-db /private/stopped-original/paper.db \
  --source-research /private/stopped-original/research \
  --target-url-file /private/empty-postgres-url \
  --target-research /private/new-postgres-research
```

The target receives checksummed migrations, all recognized source tables and
artifacts, sequence repair and queued-input relocation. Cross-database row
fingerprints are compared, normalizing timestamps to UTC. Unknown source tables
or any mismatch fail for manual review; no source data is deleted or rewritten.
Keep a failed new target quarantined rather than retrying into it. The original
account was **not** migrated by this task; actual copying/restoration used a
separate halted demonstration account.

The native daily backup timer is an uninstalled template for a brief maintenance
window around 07:00 UTC (03:00 America/New_York during daylight saving, 02:00 in
standard time). Its wrapper restarts only a backend that was running beforehand.
The application still boots PAPER OFF. Review this schedule on the intended host.
Native backups run as the authorized operator and should be exported to protected
off-host storage. Container deployments can schedule the equivalent explicit
stop/backup/start sequence externally; no hidden cron container is installed.

Actual evidence and unresolved host-reboot, disk-full, external-storage and
multiweek limitations are in [validation](VALIDATION.md) and [Phase 7](PHASE_7.md).
