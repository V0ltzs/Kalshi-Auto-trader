# Probability evidence and historical execution research

Phase 6 adds [bounded retraining, immutable availability records, shadow evaluation
and manual model governance](PHASE_6.md). Its [current validation](VALIDATION.md)
supersedes the operational test counts below; the historical evidence and its
limitations remain unchanged. Offline training aliases are not the database's
authoritative champion after registry initialization.

Validated on 2026-10-13. Execution remains paper-only; no real-money order or account path was added. The 95% conservative probability, 2% minimum net expected ROI, 70% initial allocation, 30% protected reserve, and existing trade/event/daily-loss limits remain enforced.

## What the historical evaluation shows

The NFL and NBA ensembles still use independent sports results, not exchange prices or sportsbook probabilities. Training, sigmoid calibration, uncertainty estimation, and evaluation use separate chronological partitions. Three expanding-window holdouts cover 855 NFL games and 3,944 NBA games. The per-season and pooled results are in [high_probability_models.json](reports/high_probability_models.json).

| Calibrated held-out predictions | NFL | NBA |
| --- | --- | --- |
| Predictions at or above 90% | 0 games | 33 games, 28 wins (84.85%) |
| Exact central 95% interval for that win rate | No observations: 0–100% | 68.10–94.89% |
| Predictions at or above 95% | 0 | 0 |
| Predictions passing the conservative 95% gate | 0 | 0 |

NBA's latest holdout alone has 24 predictions at or above 90%, with 20 wins. Its Brier score is 0.210064, log loss 0.608801, and overall calibration error 0.006073. NFL's latest holdout has Brier 0.227454, log loss 0.646525, and overall calibration error 0.035577. Passing overall calibration/skill checks does **not** validate the sparsely populated tail or establish profitability.

Reports include every 90–100% bin, including empty bins; raw, calibrated, and conservative stages; cumulative thresholds; unique game counts; exact binomial intervals; a one-sided 95% lower bound; and calendar-week bootstrap calibration-gap intervals when at least ten weekly clusters exist. One highest-probability team is chosen per game before inspecting labels, so mirrored home/away predictions are not counted as independent trials. Training uncertainty bins also count actual unique games instead of blindly halving tail rows. Held-out conservative diagnostics apply the same component-disagreement haircut as runtime.

Even 59 independent perfect wins are needed for a one-sided 95% lower bound to reach 95%. Games involving recurring teams are not fully independent. Week blocks do not eliminate all dependence, and exploratory bins have no multiple-comparison correction. Pooling describes different models on disjoint test seasons, not one fixed deployed model. Hashed out-of-sample prediction files and versioned model artifacts are retained in ignored `research/models/` for traceability.

Historical source release times remain imputed; injuries, weather, lineups, and advanced-stat coefficients lack point-in-time training coverage. These retrospective predictions cannot be substituted for recorded pregame forecasts in strict execution replay. Neither the high-probability sample nor an after-cost trading return supports a profitability claim.

## Actual quotes, fees, and replay

[historical_quote_coverage.json](reports/historical_quote_coverage.json) records actual public API reads:

| Market | Endpoint | One-minute candles | Settlement | Execution coverage |
| --- | --- | --- | --- | --- |
| `KXNFLGAME-26OCT12BUFLAR-LAR` | Live-data historical candles | 1,430 | YES pays $0 | Applicable October fee metadata available; historical depth and pregame forecasts missing |
| `KXNBAGAME-26JUN13NYKSAS-SAS` | Archived historical candles | 1,440 | YES pays $0 | June base fee/series coverage, historical depth, and pregame forecasts missing |

All 2,870 candle-close YES bid/ask pairs were present and uncrossed. NO bid is `1 − YES ask`; NO ask is `1 − YES bid`. Archived candle `close` fields are dollar strings, while current candles use `close_dollars`. Trade volume and trade prices are never converted into displayed liquidity. OHLC candles do not establish simultaneity of intraperiod extremes or available contract depth.

The collector uses the official historical cutoff, the live/archived market endpoints, and paginated event fee-change records. It archives response payloads under content-addressed filenames. Fee resolution chooses the changes applicable at the historical timestamp, handles event overrides and their removal, and rejects missing prior coverage or conflicting changes.

The official [fee PDF](https://kalshi.com/docs/kalshi-fee-schedule.pdf) was downloaded successfully and hashed: `c326a69f596a11e8f8be2620402d39a8d4823920c21cc97c93a114d862699601`. Its published effective date is July 7, 2026; conservative coverage begins July 8 UTC and ends at the end of the October 13 verification date. Reverify the document before extending that coverage. It confirms the 0.07 taker coefficient and zero settlement fee. Its prose specifies centicent rounding while its examples show cent ceilings. Paper accounting retains conservative cent ceilings per price-level fill; these are estimated schedule costs, not actual paid account fees.

Strict replay accepts timestamped displayed books, applicable verified fee evidence, archived pregame forecasts, training/feature availability, exact contract mappings, and exchange settlement values. It checks archive hashes and rejects payload/provenance changes. Execution uses the latest observed book available after configurable latency and the same transactional paper ledger, position sizing, reserve, gross correlation caps, depth/fee valuation, and unrealized daily drawdown used by the application. Displayed liquidity cannot be reused for repeated decisions until a new snapshot arrives. Duplicate snapshots do not replenish it. Current automatic sizing takes only the best displayed level; the underlying paper ledger walks price levels for explicitly requested paper fills.

Replay uses a temporary database and never touches the development paper account. Incomplete settlements produce null trading returns. [recorded_book_replay.json](reports/recorded_book_replay.json) verifies the complete archive/export/replay path on two actual recorded NFL/NBA books: both decisions were rejected, zero fills, and no return reported. Probability/data-quality/spread/ROI gates failed; NBA also lacked independently verified series fee history. Synthetic replay tests exercise positive fills, fees, partial settlements, shared depth, latency changes, correlation limits, and unrealized drawdown; their returns are **fixture results only**.

REST timestamps are receipt times, not exchange sequence timestamps. Displayed-book replay cannot prove queue priority, liquidity survival, hidden cancellations, exact historical latency, or actual account fees. A successful engine test is not evidence of historical strategy profitability.

From the repository root:

```bash
# Collect actual historical price/settlement/fee coverage (no fills).
.venv/bin/python scripts/backtest.py --output research/nfl-coverage.json collect --ticker KXNFLGAME-26OCT12BUFLAR-LAR

# Record current books and independent forecasts, without placing orders.
.venv/bin/python scripts/backtest.py record --ticker KXNFLGAME-26OCT26DALPHI-PHI

# Join the latest recorded evidence with official historical fee/settlement records.
.venv/bin/python scripts/backtest.py --output research/replay-input.json export --ticker KXNFLGAME-26OCT26DALPHI-PHI
.venv/bin/python scripts/backtest.py --output research/replay-report.json replay --input research/replay-input.json --latency-ms 1000

# Check current providers, schedules, contract rules, and actual books without orders.
.venv/bin/python scripts/validate_data.py --output research/data-validation.json
```

Example tickers are dated; use an actual supported future scheduled winner ticker for new recordings. Detail/order evaluation also records verified winner-contract books and forecasts whenever the read-only client fetches execution depth. Keep the ignored source/evidence/model archives with their reports; Git contains code and validation reports, not raw datasets, model binaries, or credentials.

## Licensed odds and critical data gaps

Both `SPORTSDATAIO_API_KEY` and `ODDS_API_KEY` are now bound and present. [data_integrations.json](reports/data_integrations.json) records successful licensed The Odds API responses: 125 NFL quotes and 134 NBA quotes, matched to 14 NFL and 11 NBA scheduled events with at least three fresh bookmakers. NFL SEA/DEN had nine books. Quotes must match league, exact home/away teams, and scheduled start within 60 seconds; timestamps must be neither future nor older than five minutes. Duplicate bookmakers are counted once. Conflicting event IDs fail closed. Unknown/duplicate outcomes are rejected, and two-way and three-way markets remain separate.

Consensus removes each book's vig proportionally, takes equal-book medians, and normalizes the resulting outcome vector. It reports book count and dispersion. It is informational and does not enter the model or relax any trading gate. Sportsbook overtime, tie-refund, postponement, and cancellation rules remain unverified. NFL two-way prices may describe probabilities conditional on no tie, unlike Kalshi's half-payout tie rule; no settlement-equivalence or sportsbook-derived EV claim is made.

Public ingestion succeeded with 7,548 NFL and 20,350 NBA schedule/result records, 32 NFL team-stat summaries, and 30 NBA summaries. NBA's summaries are from the last completed season and do not constitute current-season completeness. SportsDataIO production entitlement remains unconfirmed (`SPORTSDATAIO_PRODUCTION_ACCESS=false`); its requests are blocked, zero current injury records were supplied, and trial/scrambled data is prohibited. Only after confirming an authorized nonscrambled subscription should that environment setting be changed. Supply any future missing keys through secure environment settings, never chat or tracked files.

Blank injury status is `Unknown`, not an invented healthy status; unknown coverage keeps forecasts provisional and lowers data quality. Scrambled statistics/rosters and missing metric values are rejected or kept explicitly unavailable. Current NFL/NBA forecasts remain provisional (80/60 data quality in the real check) and produce no automatic trades.

## Contract and exposure protections

Winner forecasting checks the exact series/event identity, unique scheduled game, teams, original scheduled date, primary winner rule, YES subject, and one-dollar binary notional. Unsupported rules, scalar contracts, other notionals, preseason games absent from the supported schedule, and ambiguous matches have no forecast. Spread/total matches supply correlation metadata but do not receive winner probabilities.

NO full-payout probability uses the opponent's independently modeled strict-win lower bound, capped by the complementary central estimate. It does not count NFL ties as full NO wins. Expected profit excludes uncertain half/fair-price payouts conservatively. Settlement uses the exchange's matching finalized dollar value, including $0.50 ties and other fair values; NO receives the complementary dollar amount. Missing, future, disputed, contradictory, or nonbinary settlement evidence is rejected. Reconciliation supports archived markets and refuses conflicting repeated settlements.

Event, canonical-game, and team/week exposure is gross entry cost including fees. Opposite YES/NO holdings and sibling winner contracts do not net away risk. Shared liquidation depth is consumed once. Daily drawdown includes unrealized executable liquidation losses; missing/stale marks halt new paper orders. No automatic halt reset or reserve expansion was introduced.
