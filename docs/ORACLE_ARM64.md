# Oracle Always Free Ampere A1: deployment preparation

This is an **unactivated deployment candidate**, based on `phase7-local-readiness-review`
`dd10cdc`. Phase 6/7 remain dependencies; nothing is merged into main. The target
is Ubuntu 24.04 ARM64, VM.Standard.A1.Flex, **2 OCPUs / 12 GB RAM**. No Oracle
resources were created and no production service was started. Obtain owner approval
before provisioning or deployment. Native ARM64 acceptance below remains mandatory.

## Zero-dollar boundary

Use only resources explicitly marked **Always Free eligible in your home region**
and confirm the console's current cost estimate is zero before submitting anything.
A1 capacity and account eligibility are not guaranteed. If unavailable, wait: do not
substitute another shape, region, paid capacity reservation or subscription.
A historically advertised allowance is 3,000 A1 OCPU-hours and 18,000 GB-hours/month
across the tenancy; verify your current contractual allowance and all other VMs.
The requested 2/12 shape must fit the *remaining* allowance, not just its own size.
Use one minimum-size boot volume (normally about 50 GB) at the free eligible
performance level, within the tenancy's combined free boot/block allowance
(historically 200 GB). Confirm current limits; this guide cannot guarantee billing.

Do not upgrade to paid billing, buy data plans or accept trial-credit-only resources
for unattended operation. Budgets/alerts are notifications, **not spending caps**.
Paid risks include excess CPU/RAM/storage/IOPS, extra volumes, volume backups and
snapshots, object storage/requests, public/reserved IPs depending on current policy,
NAT gateways, load balancers, managed PostgreSQL, cross-region transfer, excess
egress, monitoring/log ingestion, commercial images, support and sportsbook data.
Use self-hosted PostgreSQL, local Docker logs and SSH; no paid managed services.
Use an existing private local computer for off-host backups, not a new paid service.
Provider quota exhaustion must back off; never automatically purchase more quota.
A free tier can reclaim idle instances, impose limits or have no capacity; it has
no 24/7 guarantee. Do not fabricate CPU/network load to evade reclamation.
Monitor genuine utilization and retain independently recoverable off-host backups.

## Host and private ingress (operator commands, after approval)

Create the approved VM manually, with your SSH public key. In its NSG/security list,
allow TCP 22 **only from your current public IP /32**. Do not allow 80, 443, 8000,
18080 or 5432. Retain required platform networking rules. Keep SSH key authentication,
disable password login, and verify a second SSH session before changing SSH settings.
Docker-published ports can bypass UFW; the loopback binding below is mandatory.

```sh
ssh -i ~/.ssh/oracle_a1 ubuntu@SERVER_IP
uname -m                    # must be aarch64
nproc                       # verify allocated CPU shape in OCI console too
free -h
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 git python3 ca-certificates openssl curl
sudo systemctl enable --now docker
sudo install -d -m 0755 -o ubuntu -g ubuntu /opt/kalshi-quant
git clone --branch final-predeployment-readiness --single-branch https://github.com/V0ltzs/Kalshi-Auto-trader.git /opt/kalshi-quant
cd /opt/kalshi-quant
git status --short --branch
git rev-parse HEAD          # compare with the reviewed commit, then pin it:
git switch --detach REVIEWED_COMMIT_SHA
sudo install -d -m 0700 /etc/kalshi-paper
sudo cp deploy/unattended.env.example /etc/kalshi-paper/backend.env
sudo chmod 0600 /etc/kalshi-paper/backend.env
```

Private repositories need an authorized Git credential/SSH key; never embed tokens
in clone URLs. Do not merge branches or reset an existing checkout. `sudo docker`
access is root-equivalent; do not grant the socket to untrusted users.

Generate credentials **once, for a new deployment only**. This refuses existing DB
password files. Never regenerate passwords for an existing database volume.

```sh
sudo python3 - <<'PY'
from pathlib import Path
import secrets
root = Path('/etc/kalshi-paper')
for name in ('admin-password', 'app-password'):
    with (root/name).open('x') as f:
        f.write(secrets.token_hex(32) + '\n')
    (root/name).chmod(0o444)  # Compose secrets readable inside private 0700 parent
p = root/'backend.env'
s = p.read_text().replace('REPLACE_WITH_URL_ESCAPED_PASSWORD', (root/'app-password').read_text().strip())
s = s.replace('REPLACE_WITH_AT_LEAST_32_RANDOM_BYTES', secrets.token_hex(32))
s = s.replace('BACKGROUND_WORKERS_ENABLED=true', 'BACKGROUND_WORKERS_ENABLED=false')
p.write_text(s)
p.chmod(0o600)
with (root/'compose.env').open('x') as f:
    f.write('KALSHI_RUNTIME_ENV_FILE=/etc/kalshi-paper/backend.env\n'
            'KALSHI_POSTGRES_ADMIN_FILE=/etc/kalshi-paper/admin-password\n'
            'KALSHI_APP_DATABASE_FILE=/etc/kalshi-paper/app-password\n'
            'KALSHI_PROXY_CA_FILE=/etc/ssl/certs/ca-certificates.crt\n')
(root/'compose.env').chmod(0o600)
PY
sudoedit /etc/kalshi-paper/backend.env
```

Supply only authorized SportsDataIO/Odds API credentials; set production-access
true only with verified nonscrambled production entitlement. Missing injuries or
statistics stay unavailable. Do not add Kalshi order keys or live settings. Keep
all risk settings at existing values. Research/training defaults remain daily
collection (86,400 seconds), weekly eligibility (604,800), minimum **32 NFL / 100 NBA
new completed games**, bounded experiments/shadows and manual promotion. These are
elapsed schedules, not fixed calendar times. Persisted pauses override env defaults.

```sh
sudo ./deploy/oracle-compose.sh config --quiet   # never print expanded secrets
sudo ./deploy/oracle-compose.sh build           # native ARM64; no QEMU required
sudo ./deploy/oracle-compose.sh up -d database   # database only, NO backend yet
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend python -c \
  'import platform,numpy,scipy,sklearn,xgboost,pyarrow,psycopg; assert platform.machine()=="aarch64"; print("ARM64 imports passed")'
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend pg_dump --version
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend pg_restore --version
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend ldd /usr/local/bin/pg_dump
```

Do not use `up` without service names before restoration. The override sets native
ARM64 for all services, 1.5/.4/.1 CPU caps and 6 GB/1 GB/128 MB RAM caps for
backend/DB/frontend. Remaining RAM is OS/build/cache headroom. These are starting
caps, not a native benchmark. Build sequentially if memory pressure occurs; monitor
`df -h`, `docker system df`, `docker stats`. Never prune volumes or private history.
The lock retains identical CPU ML versions. XGBoost's Linux wheel declares NCCL
even for CPU operation: pin 2.32.3 on AMD64 and the available 2.27.7 on ARM64. This
is an unused GPU communication dependency; model execution remains explicitly CPU. All base digests are multiarch OCI indexes. PG client libraries
come from the matching target architecture. Binary-only pip installation fails
closed if a wheel is unavailable; do not silently upgrade libraries or source-build
an incompatible replacement. React is built with target-native Node, served by nginx.

## Preserve and verify the existing account and artifacts

Stop the source backend gracefully. Follow [backup/restore](BACKUP_RESTORE.md) to
create a consistent trusted PostgreSQL dump/full research snapshot, or the read-only
SQLite-to-new-PostgreSQL copy. Never copy a live PostgreSQL data directory between
architectures; use the logical dump. Never initialize over an existing account.
Retain originals, financial fingerprints, champion/shadow versions and independent
manifest SHA256 off-host. No synthetic browser fixture belongs on this host.

Before moving trusted models, record numerical probes on the source architecture,
selecting **all database-registered champion/shadow versions**, not just legacy
`.active.json` aliases. Substitute the actual immutable versions:

```sh
.venv/bin/python scripts/check_model_portability.py record \
  --models /PRIVATE/research/models --reference /PRIVATE/arm-reference.json \
  --model NFL:NFL_CHAMPION_VERSION --model NBA:NBA_CHAMPION_VERSION \
  --model NBA:NBA_SHADOW_VERSION
```

Retain the printed reference SHA256 independently. The reference contains synthetic
feature probes, hashes and exact library versions; it makes no quality/profitability
claim. Only deserialize independently trusted local artifacts (joblib is executable
pickle). Copy the backup and reference into private `/srv/kalshi-transfer` using
SSH/SCP. Never copy runtime `.env` into a backup. On the destination:

```sh
sudo install -d -m 0700 /srv/kalshi-transfer
# Transfer files securely using a private user staging directory, then sudo mv them.
# Create a private URL file for the provisioned NEW EMPTY kalshi database:
sudo python3 - <<'PY'
from pathlib import Path
s = Path('/etc/kalshi-paper/backend.env').read_text()
u = next(line.split('=',1)[1] for line in s.splitlines() if line.startswith('DATABASE_URL='))
p = Path('/srv/kalshi-transfer/target-url')
with p.open('x') as f: f.write(u+'\n')
p.chmod(0o600)
PY
# Change ownership of TRANSFER COPIES only, never the retained source originals:
sudo chown -R 10001:10001 /srv/kalshi-transfer
sudo ./deploy/oracle-compose.sh run --rm -T --no-deps \
  -v /srv/kalshi-transfer:/transfer backend python scripts/recovery.py restore \
  --directory /transfer/phase7-backup-ID --sha256 TRUSTED_MANIFEST_SHA256 \
  --target-url-file /transfer/target-url --target-research /var/lib/kalshi-paper/research
sudo ./deploy/oracle-compose.sh run --rm -T --no-deps \
  -v /srv/kalshi-transfer:/transfer:ro backend python scripts/check_model_portability.py verify \
  --models /var/lib/kalshi-paper/research/models \
  --reference /transfer/arm-reference.json --sha256 TRUSTED_REFERENCE_SHA256
```

For SQLite, replace `restore` with the documented `copy-sqlite` arguments, using
source copies mounted under `/transfer`. Targets must be new/empty. A failed target
is quarantined for review, never reset/reused automatically. Hashes, library checks,
finite predictions and intervals must match (absolute tolerance 1e-8). This probe
is a limited numerical check, not a full equivalence proof. Any mismatch blocks
startup for manual investigation; never retrain/promote to hide a mismatch.

## Acceptance and activation boundary

Only after approved restore and parity checks:

```sh
sudo ./deploy/oracle-compose.sh up -d backend frontend
sudo ./deploy/oracle-compose.sh ps
curl --fail http://127.0.0.1:18080/healthz
curl --fail http://127.0.0.1:18080/api/health
curl --fail http://127.0.0.1:18080/api/operations
curl --fail http://127.0.0.1:18080/api/bot
curl --fail http://127.0.0.1:18080/api/learning
```

From your own computer, use only an SSH tunnel:

```sh
ssh -i ~/.ssh/oracle_a1 -N -L 18080:127.0.0.1:18080 ubuntu@SERVER_IP
# Open http://127.0.0.1:18080 locally. Do not open any cloud dashboard port.
```

Verify original financial records, risk exposure, 95% conservative probability,
2% minimum net ROI, 70% allocation/30% reserve, per-trade/event/correlation/drawdown
limits, models, OFF state and retained halt. Control token stays private. No deployment
command presses START, clears halt or approves a model. First startup has background
workers disabled. After owner approval, set BACKGROUND_WORKERS_ENABLED=true in the
private runtime file and `sudo ./deploy/oracle-compose.sh up -d --no-deps backend`.
Review persisted research/training controls through the authenticated dashboard;
resume them explicitly only if intended. This still does not enable paper trading.
Confirm genuine ingestion/eligibility/shadow records and authorized provider access;
known historical blockers were odds quota and production injury entitlement.

Validate on an **isolated restored paper account**: graceful restart, abrupt backend
exit, DB outage/recovery, lease expiry, worker supervision, retained halt/OFF and
no duplicate orders. Do not manufacture a production incident. Then validate a
planned host reboot with owner approval, SSH recovery, volume persistence, healthy
services and unchanged controls. Docker restart policies are configured but an
unhealthy status alone does not cause Docker to restart a process; monitor operations
as well as container health. Supervision covers application-worker failures. Inspect
`sudo ./deploy/oracle-compose.sh logs --tail 100 backend` privately for failures.
Observe real 7/14/30-day coverage, resource/disk growth and resolved outcomes before
any uptime/model-improvement claims. No profitability claim is supported here.

## Backups and supervised recovery

After a successful manual backup and isolated restore, install the *optional* timer:

```sh
sudo ./deploy/oracle-backup.sh
sudo cp deploy/kalshi-oracle-backup.service deploy/kalshi-oracle-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kalshi-oracle-backup.timer
sudo systemctl list-timers kalshi-oracle-backup.timer
sudo journalctl -u kalshi-oracle-backup.service -n 40 --no-pager
```

Daily 07:00 UTC means 03:00 New York during daylight saving / 02:00 standard time.
The wrapper locks against another scheduled backup, stops the backend gracefully,
backs up DB plus full artifacts, then restarts only if previously running (PAPER
boots OFF). Do not concurrently start a backend during maintenance. Failed backups
are service failures and require operator attention; restarting does not make an
incomplete backup valid. No pruning is enabled. Bounded Docker logs are 3 x 10 MB
per service; financial/research history is never automatically deleted. Disk alerts
and available space need regular operator review. Copy checksummed backups off-host:

```sh
sudo install -d -m 0700 /srv/kalshi-export
sudo ./deploy/oracle-compose.sh cp backend:/var/backups/kalshi-paper/. /srv/kalshi-export/
# Privately grant your SSH user access to export COPIES, then scp to your own computer.
# Keep manifest hashes independently. Remove only verified temporary export copies.
```

Test restoration into a **separate new DB/artifact directory**, following the exact
restore command above and BACKUP_RESTORE.md. Do not test by overwriting the production
volume. Keep DB and model backups paired, and stop the old owner before failover.
Never run `docker compose down -v`, `docker volume prune`, reset an account, edit
immutable metadata, automatically clear a halt, or automatically promote a model.
Local named volumes survive container restart but not loss of the VM/boot volume.
No off-host storage, alerts, Oracle uptime or native restore has been verified by
this preparation. The owner must supply the approved free host, SSH access,
trusted snapshot/checksums, provider entitlements and an existing backup destination.

## Native test commands before acceptance

Use a separate disposable test project/DB and synthetic fixtures; never point tests
at the restored financial account. The backend image includes tests and pytest:

```sh
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend python -m pytest -q
```

Without an explicit isolated `TEST_POSTGRES_URL_FILE`, PostgreSQL variants skip;
that is not full acceptance. Provision a separate disposable PostgreSQL test instance,
mount its private admin URL file read-only and set `TEST_POSTGRES_URL_FILE` inside
the test container to run those variants too. They create and drop random test
schemas/databases, so NEVER supply the production role/database. The image includes
matching native pg_dump/pg_restore. Run lint with `python -m ruff check backend scripts`
and `python -m ruff format --check backend scripts` using the same one-off container.
The frontend Docker build runs TypeScript/Vite compilation. For browser acceptance,
use a separate checkout with native Node 22, `npm ci`, and the existing synthetic
UI fixture/Playwright workflow in `.github/workflows/ci.yml`, with a new SQLite DB
and research directory. Install ARM64 Chromium and select its executable using
PLAYWRIGHT_CHROMIUM_EXECUTABLE if the packaged browser is unavailable. Never use
production artifacts or enable background workers for browser fixtures. Hosted CI
and ARM64 browser tests have not been run by this preparation.

Local preparation results and failed attempts are recorded in [validation evidence](ORACLE_ARM64_VALIDATION.md).

## Final milestone additions

Follow the numbered [deployment checklist](FINAL_DEPLOYMENT_CHECKLIST.md) and
[current readiness report](FINAL_READINESS.md); earlier counts are historical.
After restoration and before workers start, explicitly validate migrations:

```sh
sudo ./deploy/oracle-compose.sh run --rm --no-deps backend python scripts/migrate.py --require-postgresql
```

Admin mutations are limited to 60/minute, bad authentication to 20/minute. Valid
emergency STOP and explicit OFF remain available even when limits are exhausted;
all require authentication. Status polling stays read-only. A stale/replaced
backend can STOP the current owner but cannot START or change its scan interval.
Keep the existing one-worker deployment and private loopback ingress.

The optional backup unit accepts `/etc/kalshi-paper/backup.env` (mode 0600):

```text
KALSHI_BACKUP_PRUNE_VERIFIED=false
KALSHI_BACKUP_EXPORT_DIRECTORY=
```

Leave exports empty until you have an existing private destination. For an existing
free off-host filesystem mount, verify the mount and remote identity first, then
set its existing mode-0700 export directory. The wrapper copies backups after a
successful backup and fails visibly on export errors, while restarting only a
previously running backend. A local directory or mounted local disk is not an
independent off-host backup. Check hashes after transfer and test a new-target
restore; no successful export or independent-machine restore is claimed here.
Pruning remains opt-in and applies only to restore-verified backup snapshots,
using BACKUP_RETENTION with a floor of two; it never deletes financial history.
No new paid storage, backup subscription or remote host is provisioned.

Runtime hardening changes the code-bound safety fingerprint. Existing artifact
hashes remain intact, but old challenger safety/approval evidence may be stale.
Do not edit old evidence or promote to bypass it: run a fresh bounded eligible
experiment under the new code, then collect required genuine forward evidence.
