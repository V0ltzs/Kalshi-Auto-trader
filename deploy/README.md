# Persistent paper service template

`kalshi-paper.service` is a deployment template, not an installed service. A cloud
development session does not guarantee 24/7 availability. Use a dedicated Linux
host and your process supervisor for that requirement. Live execution is absent.

Before installing, provision a `kalshi` service user/group, install this project
and its locked dependencies in `/opt/kalshi-quant`, and create the private
`/etc/kalshi-paper.env` from `.env.example` with an authenticated control token.
Keep credentials out of Git. The template stores state in `/var/lib/kalshi-paper`.
Environment-file paths can override these defaults; review the actual configuration.

Preserve existing state before switching deployments. Stop the old process
gracefully and back up its SQLite database consistently (SQLite backup API or
stopped service), its research directory and private configuration. Restore the
same database, including the emergency halt, into the intended state directory.
Do not run two processes against one account. Never use multiple Uvicorn workers:
an active owner lease intentionally rejects the second process. After a crash,
the supervisor retries every five seconds while the old lease expires (default
30 seconds). No restart authorizes automatic trading.

Review/install the unit with your host's systemd tooling. It binds only to
loopback; serve the frontend and API through an authenticated HTTPS reverse proxy
appropriate to your host. Do not expose control tokens over public HTTP.
Monitor `/api/health`, `/api/bot`, worker failures and disk capacity. Back up
quotes, predictions, equity history and settlement evidence regularly. Recording
is append-only and has no automatic retention/deletion policy. Source archives
and model binaries are private local artifacts and must be backed up separately.

START requires a control token, a healthy owned worker, and a nonhalted account.
Automatic fills still require all independent probability, calibration, data,
quote, fee and risk gates. OFF blocks new bot fills even during a request already
awaiting a book. Emergency STOP also cancels pending manual paper requests and
blocks all new paper fills. Positions remain intact. Resetting a halt is an
explicit user action after fresh verified data and cleared loss conditions; it
does not START the bot. No setup command should clear a halt.

The unit's syntax is checked using local path/user substitutions in development.
Installation, reboot behavior, reverse proxy/TLS, disk-full behavior, long-term
uptime, and PostgreSQL require validation on the intended deployment host.

Phase 5 adds persistent research observation windows of 7/14/30 days and
`GET /api/research/observation?days=7` coverage/incident diagnostics. These are
collection windows, not completed uptime tests. Keep the bot OFF and any account
halt intact while recording. Verify model versions, provider freshness, recorded
snapshot gaps and settlement conflicts before interpreting results.

Restore trusted model bundles into the service research directory using the
[Phase 5 guide](../docs/PHASE_5.md) before starting. Preserve their independently
verified hashes and frozen inputs in external private storage. Never automatically
train a replacement at service startup. Missing models fail closed. Current odds
quota and unconfirmed production injury entitlement remain blockers to trade
readiness. A running heartbeat alone does not establish data/model readiness.

Back up the complete research directory and database together, including research
decisions, worker incident audit, quote snapshots, immutable predictions, modeled
fills/fees/slippage, verified settlements and equity observations. No automatic
retention exists: monitor storage capacity and keep backups off the host. SQLite
backup operations must be consistent, not copies of an actively changing file.
Database-outage incidents that cannot be persisted still require supervisor log
retention. Observe complete 7/14/30-day windows and enough resolved forecasts;
elapsed wall time or a 66.7-second smoke is not sufficient validation.

## Phase 6 research service

The same single-process backend now owns a separately leased research scheduler,
with offline training child processes. It continues independently of paper
START/STOP and respects the retained halt. Initially research is enabled; its
persisted ON/OFF state survives restart. Automatic champion activation is absent.
Review the `LEARNING_*` defaults in `.env.example` and [Phase 6](../docs/PHASE_6.md).
Allow CPU/storage for one two-thread training job, four shadow models per league,
immutable datasets and archived reports. The service supervisor must terminate
the whole process group; the application also terminates its own training child
on graceful shutdown. Restart requeues/fences attempts within a three-attempt budget.

Research artifact paths must be on **private persistent storage**, such as the
template's `/var/lib/kalshi-paper/research` volume. An ephemeral Codex workspace
or local artifact path alone is not external durable storage. Keep independent
backups and hashes off the host; no external object store is provisioned by this
change. Keep credentials/configuration separate and private.

Back up the full database and research tree consistently, including versioned
models, frozen data, job attempts, journal/checkpoint metadata, shadows and execution
evidence. The database champion registry is authoritative; legacy `.active.json`
files can still point at an older offline baseline after an approved promotion.
Restoring only those aliases does not restore current champions, decisions or history.
Stop the old host first to prevent divergent accounts. Never clear a halt for migration.
Research ownership can take up to three polling periods (normally 90 seconds) to
expire after an abrupt crash; paper ownership normally takes 30 seconds. A clean
shutdown releases both. The supervisor may retry while leases expire.

Monitor `GET /api/learning` in addition to health/bot/performance. Watch failed
jobs, retry delays, provider freshness, score conflicts, storage growth, shadow
coverage and pending manual recommendations. A heartbeat is not model readiness.
Code changes invalidate code-bound experiment/safety evidence; request a new
experiment with the new code revision instead of editing old reports. No automatic
artifact pruning is performed. Rejected experiments and decisions remain auditable.

The retained [isolated snapshot](../docs/reports/phase6_snapshot.json) contains a
demonstration account, not the user's original financial database. Verify its
independent SHA-256 and restore only into a new isolated directory for review.
Use its `isolated.db` as DATABASE_URL and its `research` directory as
RESEARCH_DIRECTORY. Keep background collection disabled for initial offline checks.
The paper bot must be OFF and halted, both champions unchanged and four challengers
visible. Choose a new private control token before any authenticated operation.

## Phase 7 dedicated-host configuration

See [Phase 7](../docs/PHASE_7.md), [recovery runbook](../docs/BACKUP_RESTORE.md)
and [provider guide](../docs/PROVIDER_CONFIGURATION.md). The Compose stack and
updated native unit require PostgreSQL explicitly. Existing development SQLite
workflows remain supported by the application; no original DB is converted in place.
The latest native unit is a PostgreSQL template: provide a private DATABASE_URL,
matching PostgreSQL clients and trusted artifacts before installation.

Prepare a dedicated Linux/amd64 Docker/Compose host. Keep its project checkout,
private configuration and persistent data separate. Image digests and runtime
lockfiles are pinned. Build outside the operational host where possible: the
managed VFS builder demonstrated severe layer-cache amplification during repeated
ML-image builds. The Dockerfile consolidates dependency installation/packaging to
reduce that overhead. Monitor build and data capacity independently.

Create a private configuration directory **outside the repository**, mode 0700.
Copy `production.env.example` into it as a mode-0600 runtime file. Generate separate
random DB admin/app passwords and a control token. Put password files in that private
directory. File-backed Compose secrets retain host permissions: make these two
password files readable to their intended container process (for example 0444
inside the owner-only 0700 parent). Never relax the parent directory or commit the
files. Give only the app password to the backend URL; use the admin credential
solely for provisioning/recovery. Provider credentials stay in the private runtime
file or a reviewed secret manager, never in the frontend.

Set only nonsecret file selectors in your shell:

```sh
export KALSHI_RUNTIME_ENV_FILE=/private/kalshi/backend.env
export KALSHI_POSTGRES_ADMIN_FILE=/private/kalshi/admin-password
export KALSHI_APP_DATABASE_FILE=/private/kalshi/app-password
export KALSHI_PROXY_CA_FILE=/etc/ssl/certs/ca-certificates.crt
```

The runtime DB URL uses host `database`, role/database `kalshi`, and the app password.
Use URL escaping. `postgres-init.sh` creates the non-superuser app role with bounded
lock/statement/idle-transaction timeouts. These initialization scripts run only on
an empty named DB volume. Do not remove an existing volume to rerun initialization.
For managed/external PostgreSQL have its operator provision equivalent ownership,
TLS/role limits and backup access instead.

```sh
docker compose -f deploy/compose.yaml config --quiet
docker compose -f deploy/compose.yaml build
docker compose -f deploy/compose.yaml up -d
```

Do not print expanded `compose config`: it includes private environment values.
Managed cloud builders may need `BUILDX_CONFIG` in a writable temporary directory;
keep Docker registry configuration unchanged. Supply the inherited proxy and
combined CA as the supported read-only build secret. Never disable certificate
verification or bake session CA files into images. Ordinary dedicated hosts use
normal trusted roots; reviewed private CA configuration can replace the selector.

The web port binds only to host loopback (default 18080); DB/backend have no public
ports. Use SSH/private authenticated HTTPS ingress, protect the control token and
retain request-size/security headers. Do not expose plain public HTTP or assume
this template provisions a domain, TLS certificate, firewall, remote identity or
multi-user authentication. It does not provision a host or prove 24/7 availability.

The backend image is read-only and nonroot; private volumes contain artifacts and
backups. The postgres volume contains DB state. Docker logs use the bounded local
driver (three 10 MB files/service). Native hosts can review the optional journal
namespace configuration. nginx logs method/path/status/duration without query
strings or authorization headers. Structured backend failures use error types and
safe actions, not raw provider exceptions or credentials. Database audit/forecast
history remains append-only; log rotation does not delete it.

Observe `/api/operations` in addition to health/bot/research. Healthy DB connection
is distinct from model readiness, provider entitlement, training permission and
paper authorization. Missing artifacts or provider data fail closed. Restore a
trusted complete DB/research pair before expecting model readiness; never train
or promote a replacement as part of deployment. Current odds/injury blockers are
explicit. The retained original account remains halted and must not be enabled
as a deployment check.

Deployment enables worker supervision. Lost heartbeat/ownership latches execution,
waits until the halt can be persisted, then exits gracefully; Docker or the native
`Restart=always` policy restarts it. PAPER boots OFF and the halt survives. A
research/training pause is not a worker failure. Resource caps (two backend CPUs,
2 GiB backend, 512 MiB DB, 64 MiB nginx) are **starter safety caps**, not measured
minimum host requirements. Actual measurements and limits of that evidence are
in the validation report. Size a host with measured headroom for ingestion/training,
DB/OS and growing private history, and verify it under its own workload.

Backups require a brief stopped-service window. The recovery runbook provides
refuse-overwrite restore and read-only SQLite-to-new-PostgreSQL copy commands.
The native backup service/timer is uninstalled; review its schedule and permissions.
Copy checksummed backups off-host and test a new-target restore. Do not run
`compose down -v` on a retained deployment. A new container using the same volume
is not an independent disaster-recovery backup.

For the opt-in Oracle Ampere A1 ARM64 profile and private SSH-only access, see
[Oracle Ubuntu deployment](../docs/ORACLE_ARM64.md). Native ARM64 acceptance is required before operation.
