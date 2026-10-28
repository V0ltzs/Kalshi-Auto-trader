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
