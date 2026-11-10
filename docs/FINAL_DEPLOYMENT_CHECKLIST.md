# Oracle first-deployment checklist (operator approval required)

No cloud resource, merge or deployment is authorized by running this preparation.
Use the complete [Oracle guide](ORACLE_ARM64.md) for secret generation and exact
restore commands. Execute these steps only after the owner approves the host and
reviewed commit. Stop on a failed integrity, safety, entitlement or cost check.

1. **Eligible VM:** in the OCI home-region console select Ubuntu 24.04 ARM64,
   VM.Standard.A1.Flex, 2 OCPUs/12 GB RAM and an Always Free eligible boot volume
   within remaining tenancy limits. Confirm the current estimate is $0. If capacity
   is unavailable, wait; do not select paid alternatives or rely on trial credits.
2. **SSH/firewall:** add your public key; restrict port 22 to your client IP /32.
   No public 80/443/8000/18080/5432 ingress. Keep password login disabled and
   verify a second key-authenticated session before modifying SSH configuration.
   `ssh -i ~/.ssh/oracle_a1 ubuntu@SERVER_IP`; verify `uname -m` is `aarch64`.
3. **Docker:** run `sudo apt-get update` and
   `sudo apt-get install -y docker.io docker-compose-v2 git python3 ca-certificates openssl curl`,
   then `sudo systemctl enable --now docker`. Review Ubuntu security updates.
4. **Checkout:** clone `final-predeployment-readiness` into `/opt/kalshi-quant`,
   compare `git rev-parse HEAD` with the reviewed commit, then
   `git switch --detach REVIEWED_COMMIT_SHA`. No automatic merge/reset.
5. **Private secrets:** follow the Oracle guide to create `/etc/kalshi-paper`
   mode 0700, runtime/selector files 0600, separate app/admin DB passwords and a
   random control token. Generate once for NEW deployment only. Initially retain
   `BACKGROUND_WORKERS_ENABLED=false`. Supply only authorized data credentials;
   never supply live Kalshi order credentials or put secrets in Git/chat/frontend.
6. **ARM64 build:** from `/opt/kalshi-quant`, run
   `sudo ./deploy/oracle-compose.sh config --quiet` and
   `sudo ./deploy/oracle-compose.sh build`. Do not print expanded secret values.
   Run the guide's native imports and pg_dump/pg_restore/ldd checks. Missing wheels
   or linkage block progress; never silently upgrade model libraries.
7. **PostgreSQL restore:** `sudo ./deploy/oracle-compose.sh up -d database` only.
   Stop the source owner and make a trusted stopped-service snapshot. Restore its
   logical dump into a NEW EMPTY target using `scripts/recovery.py restore`, the
   independently retained manifest SHA256 and a private URL file (full command in
   guide). SQLite sources use the documented read-only `copy-sqlite` procedure.
8. **Artifacts:** restore the paired complete research/model tree. Verify every
   hash, registry version and champion generation. Run the guide's
   `scripts/check_model_portability.py verify` against the source-architecture
   reference and independent checksum. Never deploy synthetic fixtures.
9. **Migrations:** run
   `sudo ./deploy/oracle-compose.sh run --rm --no-deps backend python scripts/migrate.py --require-postgresql`.
   Preserve all rows/halts and quarantine a failed new target; no resets.
10. **Start for inspection:** run
    `sudo ./deploy/oracle-compose.sh up -d backend frontend`, then
    `sudo ./deploy/oracle-compose.sh ps`. Background workers remain disabled.
    No START, halt reset or promotion is part of this step.
11. **Model predictions:** through loopback, check `/api/health`, `/api/operations`,
    `/api/learning`, `/api/research`, financial rows and independent predictions.
    Missing providers/calibration stay unavailable and block fills. Verify native
    parity, all isolated regressions and matching hashes before continuing.
12. **Workers:** only after owner approval, set BACKGROUND_WORKERS_ENABLED=true
    privately and `sudo ./deploy/oracle-compose.sh up -d --no-deps backend`.
    Inspect `/api/operations` and `/api/learning` heartbeats, collection/queue state,
    fixed thresholds, provider backoff and intended persisted research/training
    controls. Research and paper controls remain independent. No paper START.
13. **Restart:** on an isolated restored account first test worker failure, DB
    interruption, lease expiry and backend restart. Verify supervision persists
    halt before restart. Then, with owner approval, test a planned host reboot,
    SSH recovery and Docker's restart policies. Do not inject production failures.
14. **Persistence:** after restart compare DB/table/ledger hashes, financial state,
    model versions, pending-request cancellation and pauses. Named volumes alone
    do not provide recovery from loss of the host or boot volume.
15. **Backups:** execute `sudo ./deploy/oracle-backup.sh`, verify its manifest and
    perform a separate NEW-target restoration. Only then install the optional
    backup service/timer as in the guide. Verify `systemctl list-timers` and actual
    successful runs. Daily 07:00 UTC is 02:00 New York standard time / 03:00 daylight
    time. Configure only an existing private free off-host destination, or export
    manually. Leave pruning off until explicitly approved; verified-only retention
    keeps at least two. Check hashes off-host and test independent restoration.
16. **Emergency halt:** verify the retained account halt via `/api/bot` and portfolio
    records. Never reset it as setup. Verify authenticated emergency STOP/OFF works
    under rate-limit saturation on the isolated test account.
17. **PAPER OFF:** `/api/bot` must show `enabled=false`; no trades generated during
    setup. Check restart-OFF, duplicate-request and transaction/settlement tests.
18. **LIVE DISABLED:** health/bot report `live_enabled=false`. No live order client,
    funding path or order-submission keys exist. Observe genuine 7/14/30-day coverage
    and required resolved cohorts before uptime or model-improvement claims.

For the dashboard, from your computer run:

```sh
ssh -i ~/.ssh/oracle_a1 -N -L 18080:127.0.0.1:18080 ubuntu@SERVER_IP
```

Open `http://127.0.0.1:18080` locally. Do not open the dashboard publicly. Any later
HTTPS ingress needs reviewed TLS, authentication and firewall configuration.

For a manual off-host copy to your existing private computer, first make a complete
verified export on the server using the Oracle guide's stopped-service backup and
`compose cp` commands. Then stream its export directory over authenticated SSH:

```sh
# Run on your own computer; destination must be existing private local storage.
umask 077
ssh -i ~/.ssh/oracle_a1 ubuntu@SERVER_IP \
  'sudo tar -C /srv/kalshi-export -czf - .' > /PRIVATE/kalshi-backups.tar.gz
```

Do not copy private runtime credentials into that export. Independently compare
manifest checksums after extraction and test restoration on a separate target.
No off-host transfer, timer installation, VM or paid storage was created here.
