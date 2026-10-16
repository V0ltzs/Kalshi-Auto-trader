import asyncio
import logging

from .database import Audit, MarketSnapshot, Prediction
from .domain import utcnow
from .ml.service import unavailable_forecast
from .strategy import AutoPaperTrader


class Scanner:
    def __init__(
        self,
        client,
        sessions,
        paper,
        interval,
        selected_series=None,
        forecaster=None,
        sports=None,
        control=None,
        book_samples_per_league=0,
    ):
        self.client, self.sessions, self.paper, self.interval = client, sessions, paper, interval
        self.selected_series = selected_series
        self.forecaster = forecaster
        self.sports = sports
        self.control = control
        self.book_samples_per_league = book_samples_per_league
        self.heartbeat_task = None
        self.failures = 0
        self.scans = 0
        self.mark_task = None
        self.markets = {}
        self.forecasts = {}
        self.automatic_paper_trades = 0
        self.last_attempt = None
        self.last_success = None
        self.error = None
        self.running = False
        self.task = None
        self.lock = asyncio.Lock()

    async def refresh(self):
        async with self.lock:
            self.last_attempt = utcnow()
            try:
                if self.sports and await self.sports.refresh_due() and self.forecaster:
                    self.forecaster.reload()
                markets = (
                    await self.client.scan(self.selected_series)
                    if self.selected_series is not None
                    else await self.client.scan()
                )
                # Bounded rotation collects executable evidence even when no model qualifies.
                for league in ("NFL", "NBA"):
                    candidates = [m for m in markets if m.league == league]
                    for index in range(min(self.book_samples_per_league, len(candidates))):
                        slot = (self.scans * self.book_samples_per_league + index) % len(candidates)
                        current = await self.client.executable_market(candidates[slot].ticker)
                        markets[markets.index(candidates[slot])] = current
                        if self.forecaster:
                            self.forecaster.evidence.save(
                                "books",
                                current.model_dump(mode="json"),
                                "Kalshi public executable sample",
                                current.observed_at,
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
                        session.add(
                            MarketSnapshot(
                                ticker=market.ticker,
                                observed_at=market.observed_at,
                                payload=market.model_dump_json(),
                            )
                        )
                self.markets = {m.ticker: m for m in markets}
                self.forecasts = forecasts
                await self.refresh_marks()
                fills = await AutoPaperTrader(
                    self.client,
                    self.paper,
                    marker=self.refresh_marks,
                    forecaster=self.forecaster,
                    control=self.control,
                ).cycle(markets, forecasts)
                self.automatic_paper_trades += len(fills)
                self.last_success, self.error = utcnow(), None
                self.failures = 0
                self.scans += 1
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {str(exc)[:200]}"
                self.failures += 1
                logging.getLogger(__name__).exception("Market scan failed; paper trading halted")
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
            await asyncio.sleep(min(900, self.interval * 2 ** min(self.failures, 4)))

    async def refresh_marks(self):
        markets = {}
        tickers = {t["ticker"] for t in self.paper.history() if t["status"] == "open"}
        try:
            for ticker in tickers:
                market = await self.client.executable_market(ticker)
                if market.status in {"settled", "finalized"}:
                    from .kalshi import settlement_value
                    from .research.history import market_detail

                    evidence = await market_detail(self.client, ticker)
                    value = settlement_value(evidence, ticker)
                    if self.forecaster:
                        self.forecaster.evidence.save("settlements", evidence, "Kalshi finalized market")
                    for trade in self.paper.history():
                        if trade["ticker"] == ticker and trade["status"] == "open":
                            self.paper.settle_value(trade["request_id"], value)
                    continue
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

    async def heartbeat_loop(self):
        while True:
            if self.control and not self.control.beat():
                await self.stop()
                return
            await asyncio.sleep(5)

    def monitor(self):
        if not self.heartbeat_task or self.heartbeat_task.done():
            self.heartbeat_task = asyncio.create_task(self.heartbeat_loop())

    async def shutdown(self):
        if self.control and self.control.status()["worker_healthy"]:
            self.control.change(False)
        await self.stop()
        if self.heartbeat_task:
            self.heartbeat_task.cancel()
            await asyncio.gather(self.heartbeat_task, return_exceptions=True)

    def start(self):
        self.monitor()
        if not self.running:
            self.running = True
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
            "worker_active": bool(self.running and self.task and not self.task.done()),
            "last_attempt": self.last_attempt,
            "scan_count": self.scans,
            "consecutive_failures": self.failures,
            "interval_seconds": self.interval,
            "stale": not self.last_success
            or (utcnow() - self.last_success).total_seconds() > max(120, self.interval * 2),
            "trading": self.control.status() if self.control else None,
            "last_success": self.last_success,
            "error": self.error,
            "count": len(self.markets),
            "source": "Kalshi public API",
            "automatic_paper_trades": self.automatic_paper_trades,
            "auto_trading_reason": "Independent models require valid calibration, fresh critical sports data, complete portfolio marks, 95% conservative probability and 2% net ROI",
        }
