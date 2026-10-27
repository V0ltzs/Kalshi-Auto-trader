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
