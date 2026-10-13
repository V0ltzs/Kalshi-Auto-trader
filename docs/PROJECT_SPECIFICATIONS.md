# KALSHI QUANT AI — COMPLETE AUTONOMOUS SPORTS TRADING PLATFORM

## PROJECT MISSION

You are an expert quantitative trading engineer, machine learning specialist, sports analytics scientist, and full-stack software developer.

Build a complete, professional AI-powered Kalshi trading platform from scratch.

GitHub repository: `V0ltzs/Kalshi-Auto-trader`

Primary branch: `main`

The repository may initially be empty. Initialize all necessary source code, project configuration, dependencies, documentation, and tests.

The goal is to create an intelligent automated sports trading system that independently analyzes probabilities, identifies mispriced markets, manages portfolio risk, and eventually executes qualifying trades automatically.

The platform must use real data, explainable calculations, and verifiable predictions.

Do not create a mock application that only looks functional.

## 1. CORE OBJECTIVES

Build a platform capable of:

1. Scanning thousands of Kalshi markets continuously.
2. Identifying all relevant NFL and basketball markets.
3. Collecting current sports statistics, odds, injuries, and team information.
4. Independently calculating outcome probabilities.
5. Comparing Kalshi prices with external prediction markets and sportsbooks.
6. Detecting mispriced contracts and positive expected-value opportunities.
7. Ranking opportunities by probability, expected return, liquidity, and risk.
8. Automatically selecting contracts with conservative estimated win probabilities of at least 95%.
9. Executing trades automatically when explicitly authorized and all safeguards pass.
10. Managing the user's existing Kalshi portfolio.
11. Limiting total bot-managed capital to 70% of the portfolio's initial available trading funds.
12. Preserving at least 30% of the initial available funds as an untouched reserve.
13. Tracking every trade, prediction, fee, and outcome.
14. Evaluating prediction accuracy and strategy profitability.
15. Providing a professional real-time dashboard.

The bot must never assume that a 95% win probability guarantees profit.

## 2. PORTFOLIO CAPITAL MANAGEMENT — CRITICAL REQUIREMENT

The bot must use the user's existing Kalshi account and portfolio.

It must not request or initiate additional deposits, transfers, loans, or external funding.

At the start of a live trading session, retrieve the user's actual available cash balance and current positions using supported authenticated Kalshi API endpoints.

Calculate:

- Initial available cash
- Existing committed capital
- Total account equity
- Bot-managed capital allocation
- Protected cash reserve
- Current open exposure
- Remaining tradable balance

### 70% capital allocation rule

The bot is permitted to use a maximum of 70% of the available cash balance recorded when the user activates the trading session.

The remaining 30% must remain protected and unavailable to the trading engine.

Example:

Initial available cash: $1,000

Maximum bot trading allocation: $700

Protected reserve: $300

If the bot has already committed $500 to open positions, only $200 of the original allocation remains available, subject to other risk limits.

Never allocate more than the permitted trading capital.

### Mandatory capital safeguards

- Do not use protected reserve funds.
- Do not borrow money.
- Do not use leverage.
- Do not automatically deposit money.
- Do not transfer funds from external accounts.
- Do not increase the trading allocation without explicit authorization.
- Do not use capital already committed to existing positions.
- Do not double-count pending orders or unsettled contracts.
- Do not automatically spend the full 70%.
- Preserve the 30% reserve even during simultaneous orders.
- Recalculate available buying power before every order.
- Halt trading if balance or position information cannot be verified.

The 70% limit is a maximum allocation, not a trading target.

If a trade fails another risk rule, reject it even if the account has sufficient available cash.

### Existing positions

Identify positions already held in the Kalshi account.

Do not sell, modify, or interfere with pre-existing positions unless the user explicitly authorizes the bot to manage them.

Account for existing positions when calculating correlated exposure and total portfolio risk.

### Profits and losses

Maintain a persistent record of the initial session capital allocation.

Do not automatically expand the bot's authorized allocation after profits.

Losses reduce the amount of remaining usable capital.

Provide a user-controlled option to reset the allocation for a new trading session, requiring explicit authorization.

## 3. MARKET DISCOVERY ENGINE

Integrate the latest supported official Kalshi API.

Continuously discover eligible markets involving:

- NFL game winners
- NFL spreads
- NFL totals
- NFL player propositions where available
- NBA game winners
- NBA spreads
- NBA totals
- NBA player propositions where available
- WNBA markets
- NCAA basketball markets
- Other supported NFL and basketball contracts

Prioritize NFL and NBA during initial development.

Retrieve:

- Market ticker
- Event identifier
- League
- Teams
- Market rules
- YES/NO bid and ask prices
- Order book depth
- Available liquidity
- Volume
- Trading status
- Expiration time
- Settlement conditions
- Applicable fees

Use asynchronous requests, pagination, caching, rate limiting, and streaming market updates when available.

Reject stale or incomplete data.

## 4. SPORTS DATA INTELLIGENCE

Integrate authorized data providers where available, including:

- Kalshi
- Polymarket
- ESPN
- Official NFL statistics
- Official NBA statistics
- SportsDataIO
- The Odds API
- Licensed sportsbook odds providers
- NCAA statistics sources

Verify current API documentation, availability, access permissions, and pricing.

Do not invent endpoints or pretend unavailable integrations work.

Collect NFL data including:

- Team strength
- Offensive and defensive efficiency
- Quarterback statistics
- EPA per play
- Injuries
- Starting lineups
- Home-field advantage
- Weather
- Rest and travel
- Strength of schedule
- Historical results

Collect basketball data including:

- Offensive rating
- Defensive rating
- Net rating
- Pace
- Shooting efficiency
- Rebounding
- Turnovers
- Injuries
- Starting lineups
- Back-to-back games
- Home-court advantage
- Rest
- Historical results

Timestamp all important data and track source reliability.

## 5. AI PROBABILITY ENGINE

Develop separate models for NFL, NBA, WNBA, and NCAA basketball as reliable data becomes available.

Implement:

1. Elo-based ratings
2. Logistic regression
3. XGBoost or LightGBM
4. Bayesian probability estimation
5. Monte Carlo simulations
6. Market-consensus models
7. Ensemble forecasting
8. Probability calibration

The system must independently estimate the probability of each outcome.

Every forecast must include:

- Raw estimated probability
- Calibrated probability
- Conservative probability
- Prediction uncertainty
- Model disagreement
- Data quality score
- Model version
- Forecast timestamp
- Explanation of major factors

Use historical walk-forward validation.

Evaluate calibration using Brier scores, log loss, reliability diagrams, and confidence-range performance.

Do not describe predictions as 95% reliable without sufficient historical evidence.

If a model is untrained, uncalibrated, or missing critical data, mark the forecast as provisional and prohibit automatic live execution.

## 6. CROSS-MARKET PRICE COMPARISON

Compare Kalshi with available Polymarket and sportsbook odds.

Normalize all odds formats into implied probabilities.

Account for sportsbook margins.

Compare only markets with equivalent outcomes and settlement conditions.

Detect:

- Pricing discrepancies
- Positive expected-value opportunities
- Market movement
- Unusual price differences
- Liquidity differences
- Execution costs

Do not treat market price differences alone as guaranteed arbitrage.

## 7. HIGH-CONFIDENCE AUTO-TRADING STRATEGY

Strategy name: HIGH-CONFIDENCE VALUE

Default requirements:

- Conservative win probability of at least 95%
- Minimum net expected ROI of 2%
- Data quality score of at least 90/100
- Sufficient liquidity
- Acceptable spread
- Fresh market data
- Validated model calibration
- Positive expected value after fees
- Approved portfolio exposure
- No unresolved critical data warnings

All requirements must pass.

Never automatically trade solely because Kalshi's displayed price implies a 95% probability.

If no contracts qualify, execute zero trades.

## 8. EXPECTED VALUE CALCULATOR

For a YES contract paying $1 on a win:

Expected profit per contract:

EV = p − purchase price − estimated fees

Where p is the conservative estimated probability.

Expected ROI:

ROI = expected profit / total estimated acquisition cost

Calculate and display:

- Purchase price
- Market-implied probability
- Independent estimated probability
- Conservative probability
- Break-even probability
- Expected profit
- Expected ROI
- Maximum gain
- Maximum loss
- Estimated fees
- Suggested position size
- Total capital required

Support YES and NO contracts.

Use Decimal for all financial calculations.

Recalculate expected value using executable prices immediately before placing an order.

## 9. RISK MANAGEMENT ENGINE

Implement configurable risk limits.

Default safeguards:

- Maximum 70% of initial available cash allocated to bot trading
- Minimum 30% protected cash reserve
- Maximum 1% of account equity at risk per individual trade
- Maximum 3% account equity exposure per event
- Maximum 5% daily drawdown before trading stops
- No leverage
- No martingale
- No automatic doubling down
- No unauthorized deposits
- No trading on stale data

Treat the 70% capital rule as an additional ceiling, not a replacement for stricter risk limits.

Calculate aggregate exposure across correlated contracts.

Implement a global emergency stop that cancels eligible outstanding bot orders and blocks new orders.

Do not automatically liquidate positions during an emergency stop unless separately authorized.

Halt trading when critical API, data, balance, or risk systems fail.

## 10. POSITION SIZING

Support:

- Fixed fractional bankroll sizing
- Optional fractional Kelly sizing
- Liquidity-aware sizing
- Correlation-aware adjustments

Default to conservative fixed fractional sizing.

Position size must be zero when the conservative expected edge is nonpositive.

The final permitted trade size must be the smallest amount allowed by all relevant constraints, including:

- Remaining bot allocation
- Protected reserve
- Per-trade risk limit
- Per-event exposure limit
- Liquidity
- Available buying power
- Portfolio risk limits

Never place an order exceeding the authorized amount.

## 11. AUTOMATED EXECUTION ENGINE

Support three modes.

### Paper Trading

Default mode.

Simulate trades using available order book data, realistic fees, liquidity, and slippage.

Maintain virtual account balances and positions.

### Manual Approval

Prepare orders and require user confirmation before submission.

### Fully Automated Live Trading

Automatically execute qualified orders through Kalshi's authenticated trading API.

This mode must remain disabled until the user explicitly enables it.

Before enabling live trading, verify:

- Valid API credentials
- Current account balance
- Initial 70% allocation
- Protected 30% reserve
- Existing positions
- Risk limits
- Model validation
- Trading permissions
- User authorization

Support limit orders, cancellations, partial fills, order status tracking, reconciliation, duplicate prevention, and safe restart recovery.

Never place real-money trades during development or testing.

## 12. SMART OPPORTUNITY RANKING

Build the following sections:

HIGH CONFIDENCE — Markets with conservative win probabilities of at least 95%.

BEST VALUE — Markets with the highest positive expected returns.

AUTO-TRADE ELIGIBLE — Markets passing every strategy and risk requirement.

NEARLY QUALIFIED — Markets that narrowly fail requirements, with explanations.

REJECTED — Markets excluded because of insufficient probability, negative expected value, poor liquidity, missing data, or excessive risk.

OPEN POSITIONS — Current exposure and holdings.

TRADE HISTORY — Completed, canceled, and settled trades.

Rank opportunities using probability, net ROI, liquidity, uncertainty, execution quality, and diversification.

## 13. PROFESSIONAL DASHBOARD

Build a responsive dark-mode web interface using React, TypeScript, and Tailwind CSS.

Include:

### Portfolio overview

- Account equity
- Available cash
- Bot trading allocation
- Protected reserve
- Currently committed capital
- Remaining permitted trading capital
- Open exposure
- Daily profit/loss
- Total profit/loss
- Current trading mode

### Market scanner

Searchable, sortable table displaying:

- League
- Event
- Market
- YES/NO prices
- AI probability
- Conservative probability
- Expected ROI
- Liquidity
- Recommended quantity
- Trading eligibility

### Market details

Show team statistics, forecast factors, injury information, probability comparisons, model uncertainty, expected returns, order book information, and trading decisions.

### Controls

- Start/stop scanner
- Enable/disable paper trading
- Configure probability threshold
- Configure risk limits
- Configure maximum capital allocation
- Emergency stop
- Explicit live trading authorization

Display all trade activity and errors clearly.

## 14. LIVE GAME FORECASTING

In later development phases, support in-game predictions using:

- Current score
- Game clock
- Possession
- Quarter or period
- Player availability
- Live statistics
- Remaining game time

Use separately trained and validated in-game models.

Disable live-game trading when critical data is stale or unavailable.

## 15. BACKTESTING

Build historical strategy simulation using timestamp-correct data.

Avoid look-ahead bias and data leakage.

Account for fees, spreads, slippage, liquidity, and realistic execution.

Track:

- Number of trades
- Win rate
- Expected ROI
- Actual ROI
- Net profit
- Maximum drawdown
- Fees
- Forecast calibration
- Brier score
- Results by league
- Results by probability range

Do not fabricate historical prices or results.

## 16. MODEL PERFORMANCE MONITORING

Store every prediction before its event settles.

After settlement:

- Retrieve the outcome
- Compare forecast with actual result
- Calculate calibration metrics
- Update performance reports
- Detect model deterioration
- Recommend retraining

Require validation before deploying updated models to live trading.

## 17. NOTIFICATIONS

Support optional desktop, email, Telegram, and Discord notifications.

Notify when:

- A qualifying opportunity appears
- A trade executes
- An order fails
- A position settles
- A risk limit is reached
- The protected reserve is threatened
- A model becomes unreliable
- Trading is halted

## 18. SECURITY AND RELIABILITY

Never hardcode API credentials.

Use environment variables and secure configuration.

Provide `.env.example`.

Implement:

- Secure authentication
- Structured logs
- SQLite development database
- PostgreSQL production support
- Database migrations
- Health checks
- Rate limiting
- Automatic reconnection
- Safe retries
- Audit logs
- Duplicate order prevention
- Crash recovery
- Balance reconciliation

Use UTC timestamps internally.

Test all critical financial calculations and safeguards.

## 19. TECHNOLOGY STACK

Backend:
- Python 3.12+
- FastAPI
- Pydantic
- SQLAlchemy
- asyncio
- httpx
- PostgreSQL
- SQLite
- WebSockets

Machine learning:
- scikit-learn
- XGBoost or LightGBM
- pandas
- NumPy
- SciPy
- PyMC where appropriate

Frontend:
- React
- TypeScript
- Tailwind CSS
- Vite
- Recharts

Testing:
- pytest
- pytest-asyncio
- Playwright

## 20. DEVELOPMENT ROADMAP

### Phase 1 — Core Platform

Start immediately.

Build:

1. Repository structure and configuration.
2. FastAPI backend.
3. React frontend.
4. Database.
5. Kalshi NFL/NBA market scanner.
6. Probability calculation utilities.
7. Expected value and ROI calculator.
8. 70% trading allocation and 30% reserve enforcement.
9. Risk management.
10. Paper trading.
11. Basic dashboard.
12. Automated tests.

Use actual available Kalshi market data.

If trained probability models are not yet available, use clearly labeled provisional estimates only for testing. Do not represent them as validated AI predictions.

### Phase 2 — Sports Data

Integrate NFL/NBA statistics, injuries, schedules, historical outcomes, and external odds sources.

### Phase 3 — AI Forecasting

Train league-specific models, implement ensemble predictions, calibrate probabilities, and quantify uncertainty.

### Phase 4 — Trading Intelligence

Implement cross-market comparisons, advanced opportunity ranking, portfolio optimization, and position sizing.

### Phase 5 — Backtesting

Validate the strategy on historical data, including the 95% threshold and realistic execution costs.

### Phase 6 — Live Trading

Implement authenticated Kalshi order execution, manual approval, reconciliation, explicit live trading activation, and emergency controls.

### Phase 7 — Advanced Features

Add live-game models, WNBA/NCAA coverage, notifications, improved analytics, and model monitoring.

## 21. TESTING REQUIREMENTS

Write automated tests verifying:

- Correct market discovery and parsing
- Probability calculations
- Expected value and ROI
- Fee calculations
- The 95% probability threshold
- The 2% minimum net ROI requirement
- The 70% maximum trading allocation
- The 30% protected reserve
- Correct treatment of existing positions
- Prevention of duplicate orders
- Position sizing
- Event exposure limits
- Daily loss limits
- Simulated fills
- Trading halt conditions
- Crash recovery
- Protection against stale data

Test concurrent orders to ensure they cannot collectively exceed the trading allocation.

## 22. FINAL IMPLEMENTATION INSTRUCTIONS

This is a greenfield project.

Initialize the repository and `main` branch if permitted.

Create working code rather than pseudocode.

Preserve the complete specifications in:

`docs/PROJECT_SPECIFICATIONS.md`

Begin with Phase 1 and implement it end to end.

Do not wait for existing project files.

Do not fabricate model predictions, API connections, historical results, or trading performance.

Keep real-money trading disabled throughout Phase 1.

Run tests, fix failures, and document any missing credentials or external services.

Commit and push completed work to `main` if write access is available.

After Phase 1, report:

- Implemented features
- Tests executed
- Test results
- Setup instructions
- Required API credentials
- Known limitations
- Remaining development phases

Continue future development using this document as the authoritative master specification.

The ultimate objective is a reliable, data-driven Kalshi sports trading platform that can identify high-confidence positive-expected-value opportunities, execute qualifying trades automatically after authorization, and never exceed the user's configured portfolio and risk limits.