"""Opt-in read-only Kalshi connectivity check plus temporary virtual paper fill."""

import asyncio
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from app.database import make_database
from app.domain import PaperOrderRequest
from app.kalshi import KalshiClient
from app.ml.service import unavailable_forecast
from app.paper import PaperEngine


async def main():
    client = KalshiClient("https://api.elections.kalshi.com/trade-api/v2")
    try:
        for series in ("KXNFLGAME", "KXNBAGAME"):
            page = await client.get("markets", {"series_ticker": series, "status": "open", "limit": 10})
            candidates = page.get("markets", [])
            if not candidates:
                print(f"{series}: no currently open markets; fill check unavailable")
                continue
            market = await client.executable_market(candidates[0]["ticker"])
            print(
                f"{market.ticker}: fresh={market.fresh()}, YES levels={len(market.yes_asks)}, NO levels={len(market.no_asks)}, fee multiplier={market.fee_multiplier}"
            )
            if not market.yes_asks:
                raise RuntimeError("No executable YES depth for this smoke check")
            with TemporaryDirectory() as folder:
                engine, sessions = make_database("sqlite:///" + str(Path(folder) / "smoke.db"))
                paper = PaperEngine(engine, sessions, Decimal("1000"))
                forecast = unavailable_forecast(
                    "This temporary book-fill check does not claim a win estimate"
                )
                order = PaperOrderRequest(
                    request_id="real-data-paper-smoke",
                    ticker=market.ticker,
                    side="yes",
                    quantity=1,
                    limit_price=market.yes_asks[0].price,
                    acknowledge_provisional=True,
                )
                fill = paper.fill(order, market, forecast)
                assert fill["quantity"] == 1 and paper.portfolio()["cash"] >= paper.portfolio()["reserve"]
                restarted = PaperEngine(engine, sessions, Decimal("1000"))
                assert restarted.fill(order, market, forecast)["request_id"] == fill["request_id"]
                assert len(restarted.history()) == 1
                print(
                    f"Temporary PAPER fill: quantity={fill['quantity']}, cost={fill['cost']}, fees={fill['fees']}; restart replay verified"
                )
                engine.dispose()
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
