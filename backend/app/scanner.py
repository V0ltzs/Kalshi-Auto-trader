import asyncio

from .database import Audit, Prediction
from .domain import utcnow
from .probability import provisional_consensus
from .strategy import AutoPaperTrader


class Scanner:
    def __init__(self, client, sessions, paper, interval, selected_series=None):
        self.client, self.sessions, self.paper, self.interval = client, sessions, paper, interval
        self.selected_series = selected_series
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
                markets = (
                    await self.client.scan(self.selected_series)
                    if self.selected_series is not None
                    else await self.client.scan()
                )
                forecasts = {m.ticker: provisional_consensus(m.yes_bid, m.yes_ask) for m in markets}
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
                fills = await AutoPaperTrader(self.client, self.paper).cycle(markets, forecasts)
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

    def start(self):
        if not self.running:
            self.running = True
            self.task = asyncio.create_task(self.loop())

    async def stop(self):
        self.running = False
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
            "auto_trading_reason": "No trained/calibrated independent model; all forecasts provisional",
        }
