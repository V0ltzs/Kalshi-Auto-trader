"""HIGH-CONFIDENCE VALUE automated PAPER execution; never submits live orders."""

import hashlib

from .domain import PaperOrderRequest
from .finance import conservative_for, eligible, position_size


class AutoPaperTrader:
    def __init__(self, client, paper, marker=None, forecaster=None, control=None):
        self.client, self.paper = client, paper
        self.marker, self.forecaster = marker, forecaster
        self.control = control

    async def cycle(self, markets, forecasts):
        fills = []
        ticket = self.control.ticket() if self.control else None
        if self.control and not self.control.status()["enabled"]:
            return fills
        # No trained model is supplied in Phase 1: provisional forecasts always yield zero trades.
        traded = {trade["ticker"] for trade in self.paper.history()}
        for market in markets:
            if self.control and (not self.control.status()["enabled"] or self.control.ticket() != ticket):
                return fills
            if market.league not in {"NFL", "NBA"}:
                continue
            forecast = forecasts[market.ticker]
            if forecast.provisional or not forecast.validated or market.ticker in traded:
                continue
            for side in ("yes", "no"):
                if self.paper.portfolio()["halted"]:
                    return fills
                if self.marker:
                    await self.marker()
                current = await self.client.executable_market(market.ticker)
                if self.forecaster:
                    forecast = self.forecaster.forecast(current)
                    if not current.rules_verified or not current.game_id:
                        continue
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
                    request_id=key, ticker=current.ticker, side=side, quantity=qty, limit_price=ask
                )
                # Recheck quantity-dependent fees: per-order rounding affects ROI.
                if (
                    expected_value(p, ask, qty, current.fee_multiplier)["expected_roi"]
                    < policy["minimum_roi"]
                ):
                    continue
                from .paper import RiskRejected

                try:
                    fills.append(self.paper.fill(order, current, forecast, ticket=ticket, automatic=True))
                except RiskRejected as exc:
                    # A STOP/risk transition while awaiting data must never become a fill.
                    from .database import Audit
                    from .domain import utcnow

                    with self.paper.transaction() as session:
                        session.add(
                            Audit(
                                timestamp=utcnow(), action="auto_rejected", detail=f"{market.ticker}: {exc}"
                            )
                        )
                    continue
                traded.add(current.ticker)
                break
        return fills
