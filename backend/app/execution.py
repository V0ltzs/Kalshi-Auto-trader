"""Durable immediate-or-cancel PAPER requests; no exchange order endpoints."""

import asyncio

from .database import PaperAttempt, Trade
from .paper import RiskRejected


class PaperExecution:
    def __init__(self, client, paper, settings, forecaster=None, marker=None, controller=None):
        self.client, self.paper, self.settings = client, paper, settings
        self.forecaster, self.marker = forecaster, marker
        self.controller = controller

    async def submit(self, order, decision, forecast, authority=None):
        payload = order.model_dump_json()
        decision_at = self.paper.now()
        decision_quote = decision.model_dump(mode="json")
        original_forecast = forecast.model_copy(deep=True)
        champion_generation = (
            getattr(self.forecaster, "generations", {}).get(decision.league)
            if forecast.basis == "independent-sports"
            else None
        )
        price = decision.yes_ask if order.side == "yes" else decision.no_ask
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
            fresh = self.forecaster.forecast(current) if self.forecaster else original_forecast
            if fresh.model_version != original_forecast.model_version or (
                champion_generation is not None
                and getattr(self.forecaster, "generations", {}).get(current.league) != champion_generation
            ):
                raise RiskRejected("Champion changed during paper execution; request a fresh decision")
            if self.marker:
                await self.marker()
            if self.controller and self.controller.emergency_latched:
                raise RiskRejected("Emergency/risk halt is active; no paper fill")
            if authority and self.controller and self.controller.authority() != authority:
                raise RiskRejected("Automatic paper authority revoked; no fill")
            if price is None:
                raise RiskRejected("No decision-time executable price")
            context = {
                "kind": "automatic" if authority else "manual",
                "champion_generation": champion_generation,
                "decision_at": decision_at.isoformat(),
                "execution_at": self.paper.now().isoformat(),
                "decision_price": str(price),
                "decision_quote": decision_quote,
                "decision_forecast": original_forecast.model_dump(mode="json"),
                "latency_ms": self.settings.paper_execution_latency_ms,
                "execution_model": "Displayed second-book IOC; no queue priority or guaranteed exchange fill",
            }
            return self.paper.fill(order, current, fresh, bot_authority=authority, context=context)
        except BaseException as exc:
            if self.controller and not isinstance(exc, (RiskRejected, asyncio.CancelledError)):
                self.controller.latch_halt()
                try:
                    self.paper.halt()
                except Exception:
                    pass  # Memory authority stays revoked through a DB outage.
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
