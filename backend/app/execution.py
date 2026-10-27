"""Durable immediate-or-cancel PAPER requests; no exchange order endpoints."""

import asyncio

from .database import PaperAttempt, Trade
from .paper import RiskRejected


class PaperExecution:
    def __init__(self, client, paper, settings, forecaster=None, marker=None):
        self.client, self.paper, self.settings = client, paper, settings
        self.forecaster, self.marker = forecaster, marker

    async def submit(self, order, decision, forecast, authority=None):
        payload = order.model_dump_json()
        with self.paper.transaction() as session:
            prior = session.get(PaperAttempt, order.request_id)
            if prior:
                if prior.payload != payload:
                    raise RiskRejected("Request ID was already used for a different order")
                trade = session.get(Trade, order.request_id)
                if trade:
                    return self.paper.trade_dict(trade)
                raise RiskRejected("Duplicate, pending, cancelled or rejected paper request")
            session.add(
                PaperAttempt(
                    request_id=order.request_id,
                    payload=payload,
                    owner=authority[0] if authority else None,
                    generation=authority[1] if authority else None,
                    created_at=self.paper.now(),
                    status="pending",
                )
            )
        try:
            await asyncio.sleep(self.settings.paper_execution_latency_ms / 1000)
            # This second executable book can move, lose depth, or disappear.
            current = await self.client.executable_market(order.ticker)
            fresh = self.forecaster.forecast(current) if self.forecaster else forecast
            if self.marker:
                await self.marker()
            price = decision.yes_ask if order.side == "yes" else decision.no_ask
            if price is None:
                raise RiskRejected("No decision-time executable price")
            context = {
                "kind": "automatic" if authority else "manual",
                "decision_at": self.paper.now().isoformat(),
                "decision_price": str(price),
                "decision_quote": decision.model_dump(mode="json"),
                "decision_forecast": forecast.model_dump(mode="json"),
                "latency_ms": self.settings.paper_execution_latency_ms,
                "execution_model": "Displayed second-book IOC; no queue priority or guaranteed exchange fill",
            }
            return self.paper.fill(order, current, fresh, bot_authority=authority, context=context)
        except BaseException as exc:
            try:
                with self.paper.transaction() as session:
                    attempt = session.get(PaperAttempt, order.request_id)
                    if attempt and attempt.status == "pending":
                        attempt.status = (
                            "cancelled" if isinstance(exc, asyncio.CancelledError) else "rejected"
                        )
                        attempt.completed_at = self.paper.now()
                        attempt.reason = (
                            str(exc)
                            if isinstance(exc, RiskRejected)
                            else type(exc).__name__ + ": paper execution unavailable"
                        )
            except Exception:
                pass  # Original failure propagates; no transaction can fill without the DB.
            raise
