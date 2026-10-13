"""HIGH-CONFIDENCE VALUE automated PAPER execution; never submits live orders."""

import hashlib
from decimal import Decimal

from .domain import PaperOrderRequest
from .finance import eligible, position_size


class AutoPaperTrader:
    def __init__(self, client, paper):
        self.client, self.paper = client, paper

    async def cycle(self, markets, forecasts):
        fills = []
        # No trained model is supplied in Phase 1: provisional forecasts always yield zero trades.
        traded = {trade["ticker"] for trade in self.paper.history()}
        for market in markets:
            forecast = forecasts[market.ticker]
            if forecast.provisional or not forecast.validated or market.ticker in traded:
                continue
            for side in ("yes", "no"):
                if self.paper.portfolio()["halted"]:
                    return fills
                current = await self.client.executable_market(market.ticker)
                if eligible(current, forecast, side):
                    continue
                snap = self.paper.portfolio()
                policy = snap["risk_policy"]
                p = (
                    forecast.conservative_probability
                    if side == "yes"
                    else max(
                        Decimal(0),
                        1
                        - (
                            forecast.calibrated_probability
                            if forecast.calibrated_probability is not None
                            else forecast.raw_probability
                        )
                        - forecast.uncertainty,
                    )
                )
                ask = current.yes_ask if side == "yes" else current.no_ask
                levels = current.yes_asks if side == "yes" else current.no_asks
                from .finance import expected_value

                if (
                    p < policy["probability_threshold"]
                    or expected_value(p, ask, multiplier=current.fee_multiplier)["expected_roi"]
                    < policy["minimum_roi"]
                ):
                    continue
                qty = position_size(
                    ask,
                    p,
                    [
                        snap["remaining"],
                        snap["equity"] * policy["trade_fraction"],
                        snap["equity"] * policy["event_fraction"]
                        - snap["event_exposures"].get(current.event_ticker, Decimal(0)),
                    ],
                    levels[0].quantity if levels else 0,
                    current.fee_multiplier,
                )
                if not qty:
                    continue
                key = hashlib.sha256(
                    f"{current.ticker}:{side}:{forecast.model_version}:{forecast.timestamp.isoformat()}".encode()
                ).hexdigest()
                order = PaperOrderRequest(
                    request_id=key, ticker=current.ticker, side=side, quantity=qty, limit_price=ask
                )
                # Recheck quantity-dependent fees: per-order rounding affects ROI.
                if (
                    expected_value(p, ask, qty, current.fee_multiplier)["expected_roi"]
                    < policy["minimum_roi"]
                ):
                    continue
                fills.append(self.paper.fill(order, current, forecast))
                traded.add(current.ticker)
                break
        return fills
