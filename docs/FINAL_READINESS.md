# Final pre-deployment readiness

**Repository preparation passed; Oracle deployment and merge await owner approval.**
Validated implementation commit: **c44ed7c36f759476c8aab54b34c624319b24b7b6**.
Branch: **final-predeployment-readiness**, based on dd10cdc. The handoff includes
its latest documentation commit; `git rev-parse HEAD` identifies the checked-out
revision. All Phase 6/7, unattended-readiness, ARM64 and local-review ancestors are
included; main remains d5c6eb5. No force-push, reset or merge occurred.

## Consolidated pull request

The owner selected the new milestone branch so one PR can include the final fixes.
Git pushes work, but GitHub API calls return `Forbidden`. Automatic PR creation
cannot complete with this access. **No consolidated PR number/URL is claimed.**

[Create the consolidated PR manually](https://github.com/V0ltzs/Kalshi-Auto-trader/compare/main...final-predeployment-readiness?expand=1):
base **main**, compare **final-predeployment-readiness**, title
**Consolidate Phase 6/7 research and final paper-only deployment readiness**.
Paste [the prepared PR description](FINAL_PR_DESCRIPTION.md), select Create pull
request, and leave it unmerged for owner review. Do not enable auto-merge.

[Existing Phase 4 PR #1](https://github.com/V0ltzs/Kalshi-Auto-trader/pull/1) was
reviewed through its Git head, 5af8d37, without changes or closure. API access could
not confirm its current open/closed state. Its four divergent commits are not an
ancestor of the current work; a non-mutating tree preview found 14 conflicting
paths and overlapping control/performance/scanner implementations. Do not merge
it as a prerequisite. Its global STOP intent exposed a current replaced-owner gap,
now fixed in the current controller with SQLite/PostgreSQL regression coverage.

## Validation and changes

- **335 backend tests**, **13 browser tests**, production frontend build, lint,
  formatting, dependency consistency, shell and unit syntax passed.
- Python audits for both architecture pin sets and npm: **zero known dependency
  vulnerabilities**. Vite patched 6.4.4 → 6.4.6. OS image audit not performed.
- Authenticated admin mutations: bounded 60/minute; bad authentication: separate
  20/minute. Valid emergency STOP and explicit OFF remain available. No token is
  logged or placed in frontend code. Replaced owners can STOP but cannot START.
- Optional backup export to an existing private directory/mount and verified-only
  retention are prepared. Defaults perform neither transfer nor pruning. Timer
  is uninstalled; no remote destination, resource or recurring cost was created.
- All 39 ARM64 wheels/dependency constraints and four pinned multiarch image
  indexes verified; both Dockerfiles passed ARM64 **check-only** validation.
  Native ARM64 build/runtime, ML linkage and numerical parity remain host gates.

## Data, models and research

Trusted NFL/NBA champion artifact/metadata hashes match preserved evidence; frozen
inputs and out-of-sample files verify. The trusted Phase 5 bundle and Phase 6
snapshot archive verify. A copy of the retained Phase 7 demonstration backup restored
into a new disposable PostgreSQL database: **37 tables, 96 artifacts**, 12 prediction
payloads verified, zero promotion/rollback events and both champion generations 1.
Restored app retained halt, PAPER OFF and live disabled. Original backup untouched.
All **18 original database tables and 34 model files** remain unchanged; the
original account was never started or migrated. Trusted binaries remain private
external deployment inputs, intentionally excluded from Git/images.

Daily authorized collection/public refresh and reports: **86400 seconds**; weekly
eligibility: **604800 seconds**. NFL **32**, NBA **100** newly completed games;
fixed bounded experiments, shadow evaluation, immutable evidence and manual model
promotion. Research/training controls remain independent of paper authority.
Schedules are elapsed intervals, not fixed wall-clock times. Safety scanning and
settlement may run more frequently; no thresholds were lowered to create activity.

The synthetic run exercised those gates, two experiment jobs, eight challengers,
eight shadow observations, ten synthetic ledger rows, approval rejection and
restart fencing. Zero genuine forward evidence, trades or actual promotions were
created. It does not establish real-world model quality or transaction-cost profit.
Runtime hardening makes old code-bound challenger approval evidence stale; renew
it through eligible experiments and genuine forward cohorts, never by editing
artifacts or bypassing manual approval.

## Deployment blockers and next actions

Follow the [18-step checklist](FINAL_DEPLOYMENT_CHECKLIST.md) and detailed
[Oracle runbook](ORACLE_ARM64.md). Needed: owner-approved Ubuntu 24.04 A1 ARM64
host (2 OCPUs/12 GB), available Always Free capacity, confirmed $0 estimate, SSH
key/private ingress, separate private DB passwords/control token, matching trusted
DB/artifact snapshot and an existing private free off-host backup destination.
No account/VM/network/storage resource was created. Free capacity is not assumed;
never substitute paid resources, paid storage, subscriptions or trial-only credits.
Budgets are alerts, not spending caps.

Current sportsbook quota and nonscrambled production injury entitlement are not
freshly verified. Missing injuries/statistics stay unavailable. Provide only
licensed data access outside Git/chat. Native ARM64 imports, model parity, complete
host tests, new-target restoration, backup timer/export, independent restore,
monitoring, reboot/recovery and sustained 7/14/30-day coverage require actual host
validation. No 24/7 operation or profitable strategy is claimed.

PAPER remains OFF, live execution absent, halt retained and promotions manual.
Preserved protections: **95% conservative probability, 2% net ROI, 70% allocation,
30% reserve, 1% per-trade equity risk, 3% event/correlated exposure, 5% daily
high-water drawdown**, plus existing liquidity, fee, freshness, settlement,
transaction, duplicate-request and restart-OFF protections.

See [full validation](VALIDATION.md), [machine evidence](reports/final_readiness.json)
and [backup/recovery](BACKUP_RESTORE.md). GitHub PR creation and actual Oracle
acceptance remain external completion steps; the repository is prepared for review.
