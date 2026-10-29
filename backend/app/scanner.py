import asyncio
from itertools import zip_longest

from .database import Audit, MarketObservation, Prediction
from .domain import utcnow
from .ml.service import unavailable_forecast
from .research.observation import record_decisions
from .strategy import AutoPaperTrader


class Scanner:
    def __init__(self, client, sessions, paper, interval, selected_series=None, forecaster=None, sports=None):
        self.client, self.sessions, self.paper, self.interval = client, sessions, paper, interval
        self.selected_series = selected_series
        self.forecaster = forecaster
        self.sports = sports
        self.mark_task = None
        self.markets = {}
        self.forecasts = {}
        self.automatic_paper_trades = 0
        self.last_success = None
        self.error = None
        self.running = False
        self.task = None
        self.lock = asyncio.Lock()
        self.managed = False
        self.controller = self.execution = None
        self.max_slippage = 0
        self.book_budget, self.cursor, self.completed_cycles = 12, 0, 0
        self.book_coverage = {}
        self.analysis_progress = None
        self.consensuses = {}
        self.learning = None
        self.forward = None

    async def refresh(self):
        async with self.lock:
            try:
                if self.sports and await self.sports.refresh_due() and self.forecaster:
                    self.forecaster.reload()
                markets = (
                    await self.client.scan(self.selected_series)
                    if self.selected_series is not None
                    else await self.client.scan()
                )
                forecasts = {
                    m.ticker: self.forecaster.forecast(m)
                    if self.forecaster
                    else unavailable_forecast("Independent model service unavailable")
                    for m in markets
                }
                with self.sessions.begin() as session:
                    for market in markets:
                        forecast = forecasts[market.ticker]
                        session.add(
                            Prediction(
                                ticker=market.ticker,
                                observed_at=forecast.timestamp,
                                payload=forecast.model_dump_json(),
                            )
                        )
                self.markets = {m.ticker: m for m in markets}
                self.forecasts = forecasts
                await self.refresh_marks()
                if self.managed:
                    candidates = [m for m in markets if m.ticker.split("-")[0] in {"KXNFLGAME", "KXNBAGAME"}]
                    nfl = [m for m in candidates if m.league == "NFL"]
                    nba = [m for m in candidates if m.league == "NBA"]
                    # Small recording budgets must not starve either league.
                    candidates = [m for pair in zip_longest(nfl, nba) for m in pair if m is not None]
                    start = self.cursor % max(1, len(candidates))
                    selected = (candidates[start:] + candidates[:start])[: self.book_budget]
                    self.cursor += len(selected)
                    self.book_coverage = {
                        "winner_candidates": len(candidates),
                        "observed_this_cycle": 0,
                        "budget": self.book_budget,
                        "note": "Rotating real winner books; summaries without current depth cannot qualify. Spreads/totals need separate models.",
                    }
                    for summary in selected:
                        current = await self.client.executable_market(summary.ticker)
                        forecast = (
                            self.forecaster.forecast(current)
                            if self.forecaster
                            else forecasts[current.ticker]
                        )
                        self.markets[current.ticker], self.forecasts[current.ticker] = current, forecast
                        game = self.forecaster.match(current) if self.forecaster else None
                        record_decisions(
                            self.paper,
                            current,
                            forecast,
                            game,
                            self.forecaster.metadata.get(current.league, {})
                            if self.forecaster and hasattr(self.forecaster, "metadata")
                            else {},
                        )
                        if self.learning:
                            self.learning.record_shadow(current, forecast, self.paper)
                        if self.forward:
                            self.forward.capture(current, forecast)
                        with self.sessions.begin() as session:
                            session.add(
                                MarketObservation(
                                    ticker=current.ticker,
                                    observed_at=current.observed_at,
                                    payload=current.model_dump_json(),
                                )
                            )
                            session.add(
                                Prediction(
                                    ticker=current.ticker,
                                    observed_at=forecast.timestamp,
                                    payload=forecast.model_dump_json(),
                                )
                            )
                        if self.forecaster:
                            self.forecaster.evidence.save(
                                "books",
                                current.model_dump(mode="json"),
                                "Read-only Kalshi rotating current book",
                                current.observed_at,
                            )
                            game = self.forecaster.match(current)
                            if game:
                                self.consensuses[current.ticker] = self.forecaster.game_details(game)[
                                    "sportsbook_consensus"
                                ]
                        self.book_coverage["observed_this_cycle"] += 1
                        self.analysis_progress = utcnow()
                        if self.controller and self.controller.authority():
                            fills = await AutoPaperTrader(
                                self.client,
                                self.paper,
                                self.refresh_marks,
                                self.forecaster,
                                self.controller,
                                self.execution,
                                self.max_slippage,
                            ).cycle([current], {current.ticker: forecast})
                            self.automatic_paper_trades += len(fills)
                else:
                    fills = await AutoPaperTrader(
                        self.client, self.paper, marker=self.refresh_marks, forecaster=self.forecaster
                    ).cycle(markets, forecasts)
                    self.automatic_paper_trades += len(fills)
                self.last_success, self.error = utcnow(), None
                self.completed_cycles += 1
            except Exception as exc:
                self.error = f"{type(exc).__name__}: market verification failed; paper trading halted"
                self.markets = {}
                self.forecasts = {}
                self.paper.halt()
                with self.sessions.begin() as session:
                    session.add(Audit(timestamp=utcnow(), action="scanner_error", detail=self.error))
                raise

    async def loop(self):
        while self.running:
            try:
                await self.refresh()
            except Exception:
                pass  # Exposed in status; paper trading has been halted.
            await asyncio.sleep(self.interval)

    async def refresh_marks(self):
        markets = {}
        tickers = {t["ticker"] for t in self.paper.history() if t["status"] == "open"}
        try:
            for ticker in tickers:
                market = await self.client.executable_market(ticker)
                if self.forecaster:
                    self.forecaster.enrich(market)
                markets[ticker] = market
        except Exception:
            self.paper.mark_positions(markets)
            raise
        return self.paper.mark_positions(markets)

    async def mark_loop(self):
        while self.running:
            try:
                await self.refresh_marks()
            except Exception:
                self.paper.halt()
            await asyncio.sleep(15)

    def start(self):
        if not self.running:
            self.running = True
            if not self.managed:
                self.task = asyncio.create_task(self.loop())
                self.mark_task = asyncio.create_task(self.mark_loop())

    async def stop(self):
        self.running = False
        if self.mark_task:
            self.mark_task.cancel()
            try:
                await self.mark_task
            except asyncio.CancelledError:
                pass
            self.mark_task = None
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    def status(self):
        return {
            "running": self.running,
            "last_success": self.last_success,
            "error": self.error,
            "count": len(self.markets),
            "source": "Kalshi public API",
            "automatic_paper_trades": self.automatic_paper_trades,
            "completed_cycles": self.completed_cycles,
            "analysis_progress": self.analysis_progress,
            "book_coverage": self.book_coverage,
            "auto_trading_reason": "Independent models require valid calibration, fresh critical sports data, complete portfolio marks, 95% conservative probability and 2% net ROI",
        }
