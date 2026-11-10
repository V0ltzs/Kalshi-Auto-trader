# Current validation — final pre-deployment milestone

Validated implementation commit: `c44ed7c36f759476c8aab54b34c624319b24b7b6`.
Branch: `final-predeployment-readiness`, containing all required Phase 6/7,
unattended, ARM64 and local-readiness commits. See [final report](FINAL_READINESS.md).
The final documentation commit/hash is reported in the handoff; use `git rev-parse
HEAD` for the current checkout. No merge or deployment occurred.

| Check | Fresh result |
| --- | --- |
| Backend, including real isolated PostgreSQL | **335 passed**, 0 failed/skipped; 76.10s |
| Chromium browser suite after Vite patch | **13 passed**; 41.9s |
| React/TypeScript/Vite production build | Passed; 620 modules, Vite 6.4.6 |
| Ruff lint / format | Passed; 109 files |
| Prettier / pip consistency / shell syntax | Passed |
| Backup unit syntax with local path/dependency substitutions | Passed; not installed |
| AMD64 Python / ARM64 Python / npm audits | **0 known dependency vulnerabilities** |
| ARM64 wheels and active dependency closure | 39 exact wheels downloaded; passed |
| Pinned base indexes / Dockerfile ARM64 check-only | All four indexes and both checks passed |
| Trusted model/input/out-of-sample hashes | Passed; unchanged NFL/NBA champions |
| Retained backup restore into new PostgreSQL DB | 37 tables / 96 artifacts verified |
| Prediction ledger / promotion history | 12 payload hashes verified; generation 1, zero approval/rollback events |
| Original account / model files | All 18 tables / 34 files unchanged |

New coverage adds two administrative limiter tests, SQLite/PostgreSQL global STOP
replacement tests and three backup configuration/export/retention cases to the
previous 328-test baseline. STOP/OFF remains authenticated and usable under rate
saturation. Stale owners can STOP without taking ownership or changing the new
owner's scan interval; START remains fenced. Emergency halt, duplicate orders,
settlement, drawdown, correlated exposure, worker/restart and scheduler protections
remain covered. No test was removed or safeguard disabled.

The isolated synthetic workflow passed in 83.09s using 15 virtual days. It checked
daily collection, weekly eligibility, rejection at 31 NFL / 99 NBA and acceptance
at unchanged 32/100 floors; two actual offline experiments registered eight
challengers and eight shadow records. Ten synthetic prediction rows remained
excluded from genuine forward evidence. All eight forward reviews were insufficient;
manual approval attempts returned 401/409. Restart fenced stale job tokens and
preserved pauses, halt and PAPER OFF. Zero provider requests, trades or promotions.
This is lifecycle validation, not elapsed multiweek observation or profitability.

Initial audit access failed in the default sandbox; allowed proxied retries
succeeded. The fresh npm audit found GHSA-8g5g-mxqh-grgj in Vite 6.4.4; patching
to 6.4.6 cleared it. The expanded suite initially reported 333 passes/two new test
fixture failures: a substring matched `start` in a temporary directory name, and
an inherited restrictive umask defeated an intended insecure-permission fixture.
Both fixtures were corrected, preserving their assertions; final 335 passed.
One existing upstream Starlette/httpx TestClient deprecation warning remains.

Native ARM64 build/import/linkage/prediction tests, OS-image vulnerability scanning,
hosted CI status, actual Oracle startup/reboot, off-host exports/restores and
sustained coverage remain unverified. No provider API was exercised in this
milestone; current quota and injury entitlement require fresh authorized checks.
New runtime code invalidates old code-bound challenger approval evidence; never
edit frozen reports to bypass that gate. Artifact hashes remain unchanged.

[Machine evidence](reports/final_readiness.json),
[AMD64 dependency audit](reports/final_python-audit.json),
[ARM64 dependency audit](reports/final_arm64-audit.json),
[npm audit](reports/final_npm-audit-patched.json).
Historical [Phase 7 validation](VALIDATION_PHASE7.md), [local review](LOCAL_READINESS.md)
and [ARM64 preparation](ORACLE_ARM64_VALIDATION.md) remain preserved separately.
