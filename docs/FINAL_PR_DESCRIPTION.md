This PR consolidates the existing Phase 6/7 autonomous research, immutable forward
validation, supervised recovery, unattended schedules, Oracle ARM64 preparation
and local-readiness work into main for owner review. It preserves Phase 1–5,
trusted model versions, financial records, manual promotion and paper-only safety.

The final hardening adds bounded administrative rate limits with authenticated
STOP/OFF exemptions, restores global STOP from replaced controllers without
weakening START ownership, patches Vite to 6.4.6, and prepares optional private
backup export/verified-only retention. No cloud resources, paper activation,
halt reset, trusted-model promotion or live execution occurred.

Validation: 335 backend tests including real isolated PostgreSQL; 13 Chromium
browser tests; frontend build; lint/format/dependency checks; zero known npm and
AMD64/ARM64 pinned Python dependency vulnerabilities. All 39 ARM64 wheels and four
pinned base indexes verify; Docker ARM64 checks are check-only. A retained snapshot
copy restored 37 tables/96 artifacts; original 18 tables/34 model files unchanged.
Synthetic lifecycle validation checks daily/weekly gates, eight challengers/shadows,
manual approval rejection and restart fencing; it provides no profitability evidence.

Native Oracle ARM64 execution, model parity/linkage, host reboot/backup/export,
current data-provider quota/entitlement and sustained genuine forward coverage
remain acceptance gates. Detailed evidence: docs/VALIDATION.md and
docs/FINAL_READINESS.md; operator commands: docs/FINAL_DEPLOYMENT_CHECKLIST.md.

Existing Phase 4 PR #1 was reviewed read-only; its head diverges with 14 conflicting
paths. It is not merged or modified by this PR. No automatic merge is authorized.
