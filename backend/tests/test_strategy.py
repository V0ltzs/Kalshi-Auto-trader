from decimal import Decimal as D

from app.domain import Forecast
from app.strategy import AutoPaperTrader


class BookClient:
    def __init__(self, market):
        self.market = market
        self.calls = 0

    async def executable_market(self, ticker):
        self.calls += 1
        return self.market


async def test_provisional_forecasts_never_auto_trade(ledger, market, forecast):
    client = BookClient(market)
    assert await AutoPaperTrader(client, ledger).cycle([market], {market.ticker: forecast}) == []
    assert client.calls == 0 and ledger.history() == []


async def test_validated_fixture_qualifies_and_prevents_doubling_down(ledger, market):
    f = Forecast(
        raw_probability=D(".97"),
        calibrated_probability=D(".97"),
        conservative_probability=D(".96"),
        uncertainty=D(".01"),
        data_quality=95,
        model_version="TEST-FIXTURE-NOT-REAL",
        validated=True,
        provisional=False,
        factors=["Fixture"],
    )
    trader = AutoPaperTrader(BookClient(market), ledger)
    fills = await trader.cycle([market], {market.ticker: f})
    assert len(fills) == 1 and fills[0]["cost"] <= D("10")
    assert await trader.cycle([market], {market.ticker: f}) == []
    assert len(ledger.history()) == 1
