# Validation — Phase 5, October 27, 2026

Development is on `phase5-model-validation`, based on main `0cd06fe1e07165bb8b4982100a0d4f6902a2f423`. Phase 1–4 functionality and every original test remain. Main is not merged automatically. The prior report is preserved as [VALIDATION_PHASE4.md](VALIDATION_PHASE4.md).

| Check | Executed result |
| --- | --- |
| Complete backend suite | **219 passed**, zero failed/skipped; all 167 Phase 4 tests retained |
| Ruff lint / formatting | Passed for backend and scripts |
| Dependency consistency | `pip check` passed; existing lockfile unchanged |
| Frontend production build | Passed TypeScript/Vite; 618 modules |
| Frontend formatting | Prettier passed for src, tests and Playwright configuration |
| Chromium browser tests | **7 passed**, zero failed/skipped; isolated database and restored models |
| Trusted bundle restore | Passed into a clean directory; both leagues verified |
| Frozen-input reproduction | Fresh Python processes reproduced both dataset/config hashes and all held-out prediction bytes; no account DB required |
| Retained actual read-only smoke | **66.7 seconds**, two cycles, eight genuine NFL/NBA quote snapshots and 16 independent side forecasts across four canonical games |
| Paper authority / halt / restart | Isolated bot OFF and halted throughout; restart preserved records/OFF/halt; zero trades |
| Retained account integrity | All account/trade/risk rows match original pre-Phase-5 recovery backup; SHA-256 below |
| Actual execution sensitivity | 12 latency/depth scenarios, 16 side decisions, zero fills; profit and ROI unavailable |
| Historical quotes | 1,430 NFL / 1,440 NBA actual minute candles and finalized payouts; no inferred depth |
| The Odds API | Index 200; NFL/NBA odds **401 OUT_OF_USAGE_CREDITS**, not usable consensus |
| SportsDataIO | Teams/Players 200; production entitlement unconfirmed, diagnostic rows not ingested |
| Master specification | Unchanged; original SHA-256 preserved |
| GitHub hosted CI / PR creation | Not verified/completed: active outbound policy excludes api.github.com; Git branch push works |
| New cloud-machine restore / multiweek uptime / PostgreSQL / disk-full host | Not run |
| Real-money orders | None; live implementation remains absent |

The original financial row hash remains `489734dd3c026511d85673d4333c1c704ae3e6d354706ff9638ec7c0ee2f87a5`. Cash is $1,000, fixed allocation $700, reserve $300, emergency halt set and trade count zero. The master specification remains `f6f363117d83e07cb2cf730e63072fea219e34b5f2c44e85c6be743214ed311f`. Tests and smoke used isolated paper databases; no original financial record was edited or reset.

New tests cover nested chronological selection, past-only/delayed features, conservative sparse bins, promotion refusal, trusted artifact integrity and path safety, missing/corrupt model restoration, provider 401/403/429 redaction/entitlement guards, immutable observation recording, latest-forecast filtering, research thresholds that cannot authorize orders, ROI/risk rejection, future-information exclusion, conflicting/tied/cancelled settlements, bounded nonstarving settlement polling, persistent worker incidents, read-only API validation, fee proof, latency/slippage/ROI and depth stress, and archive coverage without fabricated probabilities/depth. Existing STOP during in-flight orders, emergency halt, restart, duplicate/concurrent order, exact maximum-drawdown, unrealized loss, weekly/monthly unavailable, correlation and reserve tests remain passing.

Initial new fixtures lacked game IDs/payout metadata and called an incorrect policy helper. These were corrected. A clock-consistency issue was fixed by passing the paper clock into settlement verification. A new replay fixture initially violated spread/complementary-depth constraints; its quotes were corrected while keeping price/ROI assertions. One original browser locator became ambiguous when the version appeared in two panels; it is now scoped to its original card. Import/format issues were corrected. No tests, assertions or safeguards were removed. Final runs have no unresolved test failures. One upstream Starlette/httpx TestClient deprecation warning and nonfatal npm color/update/pip-cache notices remain.

The established NFL ensemble achieved 63.45% binary accuracy, Brier 0.225225 and log loss 0.641778 over 855 held-out games. NBA achieved 65.99%, Brier 0.211824 and log loss 0.611658 over 3,944 games. Neither candidate passed the paired-week promotion guard. Central 85/90/95% counts are NFL 1/0/0 and NBA 156/33/0. Both have zero conservative-95% held-out qualifiers. NBA's 90–95% group won 28/33, not evidence of 95% reliability. Scores are retrospective expanding-procedure diagnostics, with imputed release times and selection/dependence limitations.

The smoke counts 16 side/market decision snapshots across **four canonical games**; complementary markets and repeated observations are not statistically independent samples. Independent means that model probabilities exclude exchange prices. The actual smoke produced zero conservative-95%, zero net-ROI-2% and zero all-gates qualifiers. The current paper account remains halted; no trade was forced. Current odds quota and unconfirmed production injury entitlement keep licensed completeness unavailable. Missing statistics, injuries, lineups, weather, historical depth and predictions were not invented. Actual old candles lack full execution inputs, and the bounded forward record has no settlements. Historical executable profitability is **unmeasurable**; no profitable strategy is claimed.

The framework can collect 7/14/30-day evidence without a browser, but those observation periods and a dedicated always-on deployment have not been completed. Elapsed wall time is not proof of continuous coverage. Model export/restore was tested in fresh directories/processes, not on a separate cloud machine. Keep the trusted ignored bundle in independent durable private storage.

The saved environment draft adds `api.github.com` and updates startup guidance while preserving credentials, install script and other domains. Saving a draft does not apply/publish it; the active policy still blocks GitHub API calls. Review/save the network change and publish the environment before retrying PR creation. No authentication token is requested or extracted. The concrete `gh pr create` attempt failed with `Post https://api.github.com/graphql: Forbidden`. Git push to the authorized branch succeeds; main remains unchanged.

Evidence: [summary](reports/phase5_validation.json), [model/range/stability results](reports/phase5_models.json), [bundle](reports/phase5_model_bundle.json), [restore](reports/phase5_restore.json), [reproduction](reports/phase5_reproducibility.json), [providers](reports/phase5_providers.json), [continuous run](reports/phase5_continuous.json), [historical coverage](reports/phase5_historical_coverage.json), [sensitivity](reports/phase5_replay_sensitivity.json), [financial integrity](reports/phase5_financial_integrity.json). See [PHASE_5.md](PHASE_5.md) for commands, design and limitations.
