# Implementation status

Phase 1 remains implemented: FastAPI, React dashboard, read-only Kalshi scanner, Decimal EV/fees, persistent virtual account, fixed allocation/reserve, event/trade limits, paper execution, duplicate protection, and tests.

Phase 2–3 code and the public-data/model workflow are now implemented. [PHASE_2_3.md](PHASE_2_3.md) gives exact source coverage, walk-forward model metrics, risk changes, validation results, and credential blockers. Licensed current injuries and sportsbook odds still require production keys and real-response verification. Independent current forecasts stay provisional when critical data is unavailable.

Daily risk now uses executable liquidation equity and unrealized loss. Canonical game and team/week groups constrain correlated exposure across different market/event identifiers. Missing marks/correlation metadata block automated eligibility. Live execution remains absent.

The trained historical models currently have zero forecasts clearing the conservative 95% gate. Historical calibration is not a profitability claim. Advanced statistics are available for research; injury/weather/lineup/advanced-stat model coefficients require timestamp-correct feature histories.

Remaining phases from the authoritative specification:

4. Trading intelligence: verified settlement equivalence, diversification, optional Kelly sizing, optimization, and advanced correlation modeling.
5. Backtesting: actual timestamp-correct historical books, fees, slippage, execution constraints, leakage safeguards, and profitability evaluation.
6. Live trading: only after separate authorization, verified account/positions, protected allocation, model/data readiness, reconciliation, and execution safeguards. This code does not implement or activate it.
7. Advanced features: separately validated in-game models, streaming, expanded WNBA/NCAA models, notifications, and model monitoring/retraining governance.

Production migrations, multi-user authentication, PostgreSQL integration testing, and deployment hardening also remain outstanding. [VALIDATION.md](VALIDATION.md) records current checks. [PROJECT_SPECIFICATIONS.md](PROJECT_SPECIFICATIONS.md) is unchanged and authoritative.
