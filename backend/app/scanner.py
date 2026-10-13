import asyncio

from .database import Audit, Prediction
from .domain import utcnow
from .ml.service import unavailable_forecast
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
                fills = await AutoPaperTrader(
                    self.client, self.paper, marker=self.refresh_marks, forecaster=self.forecaster
                ).cycle(markets, forecasts)
                self.automatic_paper_trades += len(fills)
                self.last_success, self.error = utcnow(), None
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {str(exc)[:200]}"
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
            "auto_trading_reason": "Independent models require valid calibration, fresh critical sports data, complete portfolio marks, 95% conservative probability and 2% net ROI",
        }
