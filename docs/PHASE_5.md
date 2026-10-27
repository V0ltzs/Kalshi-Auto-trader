# Model restoration and forward validation

Phase 5 uses `phase5-model-validation`, based on main
`0cd06fe1e07165bb8b4982100a0d4f6902a2f423`. Main is not merged automatically.
The [Phase 5 request](PHASE_5_SPECIFICATIONS.md) supplements the unchanged
[master specification](PROJECT_SPECIFICATIONS.md). Existing Phase 1–4 features,
emergency halt and financial records are preserved. Live-money execution is absent.

## Trusted restoration and reproduction

The unavailable original binaries were not recovered. Genuine normalized NFL/NBA
results reproduced the established independent ensemble procedure and supported
candidate comparisons. New versioned artifacts include frozen Game JSONL inputs,
held-out predictions, feature/config/data/code hashes, library versions, artifact
checksums and an atomic active pointer. Missing, corrupt, wrong-league or
unsupported-feature artifacts fail closed, without a Kalshi-price fallback.
Background workers never retrain. Training is an explicit CLI/dashboard action.

With locked dependencies installed, from the repository root:

```bash
.venv/bin/python scripts/model_workflow.py train --report-directory research/phase5-reports
.venv/bin/python scripts/model_workflow.py verify
.venv/bin/python scripts/model_workflow.py export --bundle research/phase5-models.tar.gz
```

Keep the exported bundle in trusted private storage **outside the ephemeral cloud
workspace**, with an independently retained SHA-256. No model binaries are in Git.
A prepared snapshot is not an independently verified backup. This session's
[bundle manifest](reports/phase5_model_bundle.json) records SHA-256
`0507f39982d70b35d1f146258f48f256ecedbac98124f8590651151bbbc8c004`.
After securely transferring that exact bundle to another environment:

```bash
.venv/bin/python scripts/model_workflow.py restore \
  --bundle research/phase5-models.tar.gz \
  --sha256 0507f39982d70b35d1f146258f48f256ecedbac98124f8590651151bbbc8c004 \
  --directory research/models
.venv/bin/python scripts/model_workflow.py verify
```

Restore verifies archive/member hashes, size limits, paths, links and model
metadata/version before promoting pointers. It preserves immutable versions and
rejects conflicting bytes. Checksums cannot make untrusted pickle safe; use only
trusted training artifacts and a digest verified independently of the download.

To repeat an experiment, use the verified metadata's `training_input.file` and
`configuration.as_of`. Repeat separately for each league:

```bash
.venv/bin/python scripts/model_workflow.py train --league NFL \
  --input '<verified-frozen-games.jsonl>' --as-of '<original-aware-ISO-cutoff>' \
  --directory research/reproduced-models --report-directory research/reproduced-reports
```

Frozen-input training needs no account database. Clean directories and fresh
Python processes reproduced input/configuration hashes and **all held-out
prediction bytes** for both leagues. A new training run has a new version/time;
identical pickle bytes are not promised. A separate new cloud machine and
cross-platform equivalence were not tested. Restart after CLI restore/training
to load the active versions; startup stays OFF and preserves halts. See
[reproducibility evidence](reports/phase5_reproducibility.json).

## Independent model comparison and uncertainty

Research adds past-only recent scoring margin, opponent strength, back-to-back
and seven-day schedule congestion to the established nine inputs. Own-game,
simultaneous and unavailable result labels cannot enter pregame state. Families
include calibrated home prior, Elo, logistic, histogram gradient boosting,
XGBoost, established ensemble and advanced ensemble. Exchange prices, sportsbook
prices and upstream predictions are excluded from model features.

Three expanding chronological outer folds reserve separate calibration,
uncertainty and test seasons. Earlier nested train/calibration/selection splits
choose a family using a fixed complexity order and one-standard-error Brier rule.
Promotion requires lower log loss and an entirely negative paired whole-week
Brier-difference 95% interval versus the established ensemble. **Neither league's
candidate passed; both established ensembles remain active.**

| Active procedure | Held-out unique games | Binary accuracy | Brier | Log loss |
| --- | ---: | ---: | ---: | ---: |
| NFL established ensemble | 855 | 63.45% | 0.225225 | 0.641778 |
| NBA established ensemble | 3,944 | 65.99% | 0.211824 | 0.611658 |

Accuracy/Brier/log loss use both strict team-win rows; ties are nonwins for both
NFL teams. Range diagnostics choose one favorite per game without outcome labels.
Pooled scores evaluate expanding models, not one fixed model. Promotion uses
comparison holdouts; they are not a new untouched test of the final choice.
Historical receipt times are conservatively imputed, not archived live timestamps.
Classification scores do not establish executable returns.

NFL shadow Brier was 0.222431, with paired difference interval −0.005786 to
+0.000232. NBA shadow Brier was 0.214755, interval +0.001848 to +0.004021.
General calibration validation remains separate from high-confidence eligibility.

| Central probability at least | NFL games / wins | NBA games / wins |
| --- | ---: | ---: |
| 85% | 1 / 1 | 156 / 139 |
| 90% | 0 / 0 | 33 / 28 |
| 95% | 0 / 0 | 0 / 0 |

Both leagues have **zero conservative-95% held-out qualifiers**. NBA's 90–95%
range won 28/33 (84.85%); its exact central 95% interval is approximately
68.1–94.9%, with fewer than 100 games. It does not establish 95% reliability.
All requested disjoint ranges (50/60/70/80/85/90/95/100) include counts, means,
win rates, calibration gaps, Brier/log loss, exact intervals, week uncertainty,
and season/team stability in [the model report](reports/phase5_models.json).
Empty metrics are unavailable.

Runtime bounds use a separate later season, one target/game/bin, at least 100
games and 10 week clusters, 13-bin Bonferroni one-sided exact bounds widened by
week bootstrap, and disagreement haircuts. Sparse bins return [0,1], not invented
certainty. Recurring teams, imperfect dependence correction, retrospective
revisions, exploratory comparisons and post-selection inference limit conclusions.

## Data availability

| Input | Current evidence and treatment |
| --- | --- |
| NFL/NBA schedules/results | Genuine public archives with hashes/timestamps; past-only features; historical release times imputed |
| Current team statistics | Genuine public summaries; never inserted into historical games as previously known features |
| NFL QB status / timestamped injuries | Production entitlement unconfirmed; missing effects are not invented |
| NBA lineups / minutes / availability / pace-efficiency history | Required point-in-time histories not established; unavailable as validated inputs |
| Venue / weather / travel / time zones | Complete historical coverage not established; unavailable as model features |
| Authorized sportsbook odds | Index HTTP 200; NFL/NBA odds `401 OUT_OF_USAGE_CREDITS`; consensus unavailable |
| SportsDataIO production injuries | Teams/Players HTTP 200; production entitlement still unconfirmed; diagnostic rows not ingested |

Run `.venv/bin/python scripts/audit_providers.py` for sanitized read-only checks.
Both bindings exist. Actual responses contained NFL 32 teams/6,253 players and
NBA 30 teams/522 players. HTTP 200 or absent scrambling flags do not establish
paid nonscrambled entitlement. Confirm it with the provider before changing the
production-access flag. Historical injury/lineup/advanced-stat access is unverified.
Restore The Odds API account credits or await its legitimate quota reset; changing
authentication syntax cannot fix exhausted usage. Keys/raw errors are never logged.
See [provider evidence](reports/phase5_providers.json).

Licensed consensus retains exact team/time/outcome matching and margin removal.
It is comparison-only; cross-venue settlement equivalence remains unverified.
Unavailable odds never supply missing features or authorize a trade.

## Forward observations and execution research

Additive research tables retain side-specific predictions, model versions, game/
start mapping, training provenance, actual quotes/depth, estimated fees/ROI and
all rejection reasons. Collection works while the bot is OFF or halted. Worker
failure incidents and provider feed history survive successful retries. Financial
account/trade/risk records are unchanged.

`GET /api/research/watchlist` filters central probability at 85/90/95%, sport,
ticker, primary rejection and sorting/pagination. It selects the latest ticker/
side snapshot before filtering, preventing stale high forecasts from lingering.
Every row is observation-only; recorded eligibility cannot authorize an order.
There is no watchlist execution endpoint. Original conservative 95%, net ROI 2%,
70% allocation, 30% reserve, 1% trade, 3% event/game/team-week and 5% daily
drawdown protections remain enforced.

`GET /api/research/observation?days=7|14|30` reports actual coverage, rejections,
probability/ROI counts, provider/model state and forward outcomes. Earliest recorded
pregame target/model forecasts require verified exchange payouts and comparable
final sports scores. Future information, conflicts and fair-price cancellations
are excluded; NFL ties are not wins. Forecasts are never rewritten. Settlement
reconciliation checks event/rules identity and rotates bounded pending markets
to avoid starvation. Contract conflicts preserve/latch the paper halt.

The dashboard adds actual model scores/comparisons, calibration/sample charts,
uncertainty tables, provider readiness, observation filters and coverage summaries.
All existing controls, paper performance and manual research remain available.

```bash
.venv/bin/python scripts/replay_sensitivity.py \
  --directory research/phase5-forward-evidence/research \
  --output research/phase5-replay-sensitivity.json
```

The 12 scenarios combine 0/250/1,000/3,000 ms latency and 100/50/10% displayed
depth. Only recorded arrival-time prices are used; depth stress reduces available
contracts without rewriting evidence. Slippage, ROI, reserve/exposure and settlement
identity/rules checks remain enforced. Candles never become depth; historical
predictions are never fabricated. Contemporaneous PDF/hash and event/series proof
can validate a newly recorded book but cannot extend historical PDF coverage.
Conservative scheduled fees are estimates, not actual exchange paid fees. Queue
priority, competition, hidden cancellation and market impact remain unknown.

Actual historical collection returned 1,430 NFL and 1,440 NBA minute candles
with consistent complementary close quotes and finalized payouts. Historical
displayed depth and pregame model decisions are missing; the older NBA date also
lacks applicable fee coverage. Historical executable profitability is therefore
**unmeasurable**. The retained forward sample has 16 archived book records
(eight quote snapshots recorded by two collectors), 16 side decisions, no
settlements and zero fills across all scenarios. Net profit/ROI are null.
The zero-return no-trade reference is not strategy profitability.

## Extended observation and bounded validation

The framework can collect 7/14/30-day evidence; those periods have **not** elapsed.
Elapsed wall time alone does not prove continuous coverage. Use a dedicated host
and [single-process supervisor guidance](../deploy/README.md), persistent storage,
verified models and configured providers. The browser can be closed. Keep the bot
OFF and preserve its halt while collecting; never reset it for observation.

Back up SQLite consistently and preserve the complete research directory, including
execution evidence and trusted model manifests. Monitor disk growth, incidents,
heartbeat, provider freshness and collection gaps. There is no automatic deletion.
Restart stays OFF and preserves history/halts; never run multiple backend workers
against one database. No 24/7 deployment guarantee is established by a cloud task.

The [retained bounded run](reports/phase5_continuous.json) lasted **66.7 seconds**,
completed two actual cycles, and recorded eight NFL/NBA quote snapshots and 16
independent side forecasts using clean-restored models in a new isolated halted
paper account. These are side/market snapshots across four canonical games, not 16 statistically independent games. No forecast passed conservative 95% or net ROI 2%; no trade was
forced. Restart remained OFF with persistent observations. Retained financial rows
match the original recovery backup. See [validation and limitations](VALIDATION.md).
This is not multiweek uptime, deployment, real-fill or profitability evidence.
