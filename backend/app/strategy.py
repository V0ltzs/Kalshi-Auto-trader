"""HIGH-CONFIDENCE VALUE automated PAPER execution; never submits live orders."""

import hashlib
from decimal import Decimal

from .domain import PaperOrderRequest
from .finance import conservative_for, eligible, position_size


class AutoPaperTrader:
    def __init__(
        self, client, paper, marker=None, forecaster=None, controller=None, execution=None, max_slippage=0
    ):
        self.client, self.paper = client, paper
        self.marker, self.forecaster = marker, forecaster
        self.controller, self.execution, self.max_slippage = controller, execution, max_slippage

    async def cycle(self, markets, forecasts):
        fills = []
        # No trained model is supplied in Phase 1: provisional forecasts always yield zero trades.
        traded = {trade["ticker"] for trade in self.paper.history()}
        for market in markets:
            authority = self.controller.authority() if self.controller else None
            if self.controller and not authority:
                return fills
            forecast = forecasts[market.ticker]
            if forecast.provisional or not forecast.validated or market.ticker in traded:
                continue
            for side in ("yes", "no"):
                if self.paper.portfolio()["halted"]:
                    return fills
                current = await self.client.executable_market(market.ticker)
                if self.forecaster:
                    forecast = self.forecaster.forecast(current)
                if self.marker:
                    await self.marker()
                if eligible(current, forecast, side):
                    continue
                snap = self.paper.portfolio()
                policy = snap["risk_policy"]
                if snap["halted"] or not snap["marks_complete"] or not snap["correlation_complete"]:
                    continue
                p = conservative_for(forecast, side)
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
                    [self.paper.permitted_budget(snap, current)],
                    levels[0].quantity if levels else 0,
                    current.fee_multiplier,
                )
                if not qty:
                    continue
                key = hashlib.sha256(
                    f"{current.ticker}:{side}:{forecast.model_version}:{forecast.timestamp.isoformat()}".encode()
                ).hexdigest()
                order = PaperOrderRequest(
                    request_id=key,
                    ticker=current.ticker,
                    side=side,
                    quantity=qty,
                    limit_price=min(ask + self.max_slippage, Decimal(".99")),
                )
                # Recheck quantity-dependent fees: per-order rounding affects ROI.
                if (
                    expected_value(p, ask, qty, current.fee_multiplier)["expected_roi"]
                    < policy["minimum_roi"]
                ):
                    continue
                if self.execution:
                    from .paper import RiskRejected

                    try:
                        fill = await self.execution.submit(order, current, forecast, authority)
                    except RiskRejected:
                        continue
                else:
                    fill = self.paper.fill(order, current, forecast)
                fills.append(fill)
                traded.add(current.ticker)
                break
        return fills
