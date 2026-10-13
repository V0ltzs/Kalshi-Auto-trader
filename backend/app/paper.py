"""Transactional paper ledger. Database locks enforce limits across workers/restarts."""

import hashlib
import json
from contextlib import contextmanager
from decimal import Decimal

from sqlalchemy import select, text

from .database import Account, Audit, RiskPolicy, Trade
from .domain import Forecast, Market, PaperOrderRequest, utcnow
from .finance import taker_fee

D = Decimal


class RiskRejected(ValueError):
    pass


class PaperEngine:
    def __init__(self, engine, sessions, initial_cash: Decimal):
        self.engine, self.sessions = engine, sessions
        with self.transaction() as session:
            account = session.get(Account, 1)
            if session.get(RiskPolicy, 1) is None:
                session.add(RiskPolicy(id=1))
            if account is None:
                session.add(
                    Account(
                        id=1,
                        initial_cash=initial_cash,
                        cash=initial_cash,
                        allocation=initial_cash * D(".70"),
                        reserve=initial_cash * D(".30"),
                        realized_pnl=0,
                        day_pnl=0,
                        day=utcnow().date().isoformat(),
                        day_equity=initial_cash,
                    )
                )

    @contextmanager
    def transaction(self):
        with self.sessions() as session:
            try:
                if self.engine.dialect.name == "sqlite":
                    session.execute(text("BEGIN IMMEDIATE"))
                else:
                    # Singleton initialization and all financial mutations share this lock.
                    session.execute(text("SELECT pg_advisory_xact_lock(74109530)"))
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    @staticmethod
    def snapshot(session, account):
        positions = list(session.scalars(select(Trade).where(Trade.status == "open")))
        exposure = sum((p.cost for p in positions), D(0))
        equity = account.cash + exposure  # Cost basis, not a fabricated mark-to-market valuation.
        remaining = max(
            D(0),
            min(
                account.allocation - exposure + min(D(0), account.realized_pnl),
                account.cash - account.reserve,
            ),
        )
        policy = session.get(RiskPolicy, 1)
        event_exposures = {}
        for position in positions:
            event_exposures[position.event_ticker] = (
                event_exposures.get(position.event_ticker, D(0)) + position.cost
            )
        return {
            "event_exposures": event_exposures,
            "risk_policy": {
                field: getattr(policy, field)
                for field in (
                    "trade_fraction",
                    "event_fraction",
                    "drawdown_fraction",
                    "probability_threshold",
                    "minimum_roi",
                )
            },
            "allocation_fraction": account.allocation / account.initial_cash,
            "mode": "paper",
            "initial_cash": account.initial_cash,
            "cash": account.cash,
            "equity": equity,
            "equity_basis": "cost",
            "allocation": account.allocation,
            "reserve": account.reserve,
            "exposure": exposure,
            "remaining": remaining,
            "realized_pnl": account.realized_pnl,
            "daily_pnl": account.day_pnl,
            "halted": account.halted,
            "live_enabled": False,
            "open_positions": len(positions),
        }

    @staticmethod
    def roll_day(account):
        today = utcnow().date().isoformat()
        if account.day != today:
            account.day, account.day_pnl = today, D(0)
            account.day_equity = account.initial_cash + account.realized_pnl
            # An emergency or drawdown halt never resets automatically.

    def portfolio(self):
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account)
            return self.snapshot(session, account)

    @staticmethod
    def trade_dict(trade):
        return {
            "request_id": trade.request_id,
            "ticker": trade.ticker,
            "event_ticker": trade.event_ticker,
            "side": trade.side,
            "quantity": trade.quantity,
            "requested_quantity": trade.requested_quantity,
            "cost": trade.cost,
            "fees": trade.fees,
            "status": trade.status,
            "payout": trade.payout,
            "created_at": trade.created_at,
            "fills": json.loads(trade.fills),
            "forecast": json.loads(trade.forecast),
        }

    def history(self):
        with self.sessions() as session:
            return [
                self.trade_dict(t) for t in session.scalars(select(Trade).order_by(Trade.created_at.desc()))
            ]

    def fill(self, order: PaperOrderRequest, market: Market, forecast: Forecast):
        fingerprint = hashlib.sha256(order.model_dump_json().encode()).hexdigest()
        with self.transaction() as session:
            duplicate = session.get(Trade, order.request_id)
            if duplicate:
                if duplicate.fingerprint != fingerprint:
                    raise RiskRejected("Request ID was already used for a different order")
                return self.trade_dict(duplicate)
            account = session.get(Account, 1)
            self.roll_day(account)
            if account.halted:
                raise RiskRejected("Emergency stop or daily loss halt is active")
            if not market.fee_verified:
                raise RiskRejected("Verified market fee schedule required")
            if order.ticker != market.ticker or not market.fresh():
                raise RiskRejected("Fresh matching open market required")
            if forecast.provisional and not order.acknowledge_provisional:
                raise RiskRejected("Explicit acknowledgement of provisional manual paper experiment required")
            snap = self.snapshot(session, account)
            policy = session.get(RiskPolicy, 1)
            if account.day_pnl <= -account.day_equity * policy.drawdown_fraction:
                raise RiskRejected("Daily drawdown limit reached")
            event_exposure = sum(
                (
                    t.cost
                    for t in session.scalars(
                        select(Trade).where(Trade.event_ticker == market.event_ticker, Trade.status == "open")
                    )
                ),
                D(0),
            )
            budget = max(
                D(0),
                min(
                    snap["remaining"],
                    snap["equity"] * policy.trade_fraction,
                    snap["equity"] * policy.event_fraction - event_exposure,
                ),
            )
            levels = market.yes_asks if order.side == "yes" else market.no_asks
            quantity, cost, fees, fills = 0, D(0), D(0), []
            # Walk actual executable order book levels; partial fill at the risk/liquidity limit.
            for level in sorted(levels, key=lambda x: x.price):
                if level.price > order.limit_price or quantity >= order.quantity:
                    break
                maximum = min(level.quantity, order.quantity - quantity)
                low, high = 0, maximum
                while low < high:
                    mid = (low + high + 1) // 2
                    proposed = level.price * mid + taker_fee(mid, level.price, market.fee_multiplier)
                    if cost + proposed <= budget:
                        low = mid
                    else:
                        high = mid - 1
                if low:
                    fee = taker_fee(low, level.price, market.fee_multiplier)
                    cost += low * level.price + fee
                    fees += fee
                    quantity += low
                    fills.append({"price": str(level.price), "quantity": low, "fee": str(fee)})
                if low < maximum:
                    break
            if not quantity:
                raise RiskRejected("No fill allowed by executable liquidity, limit price, and risk limits")
            account.cash -= cost
            if account.cash < account.reserve:
                raise RiskRejected("Protected reserve would be breached")
            trade = Trade(
                request_id=order.request_id,
                fingerprint=fingerprint,
                ticker=market.ticker,
                event_ticker=market.event_ticker,
                side=order.side,
                quantity=quantity,
                requested_quantity=order.quantity,
                cost=cost,
                fees=fees,
                created_at=utcnow(),
                status="open",
                payout=0,
                forecast=forecast.model_dump_json(),
                fills=json.dumps(fills),
            )
            session.add(trade)
            session.add(Audit(timestamp=utcnow(), action="paper_fill", detail=order.request_id))
            session.flush()
            return self.trade_dict(trade)

    def settle(self, request_id: str, winning_side: str):
        if winning_side not in {"yes", "no"}:
            raise RiskRejected("Binary verified outcome required")
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account)
            trade = session.get(Trade, request_id)
            if not trade:
                raise RiskRejected("Unknown paper trade")
            if trade.status == "settled":
                return self.trade_dict(trade)
            payout = D(trade.quantity) if trade.side == winning_side else D(0)
            account.cash += payout
            pnl = payout - trade.cost
            account.realized_pnl += pnl
            account.day_pnl += pnl
            trade.status, trade.payout, trade.settled_at = "settled", payout, utcnow()
            policy = session.get(RiskPolicy, 1)
            if account.day_pnl <= -account.day_equity * policy.drawdown_fraction:
                account.halted = True
            session.add(Audit(timestamp=utcnow(), action="paper_settlement", detail=request_id))
            return self.trade_dict(trade)

    def configure(self, request):
        with self.transaction() as session:
            account = session.get(Account, 1)
            snap = self.snapshot(session, account)
            allocation = (account.initial_cash * request.allocation_fraction).quantize(
                D(".01"), rounding="ROUND_FLOOR"
            )
            reserve = account.initial_cash - allocation
            if allocation > account.allocation and not request.authorize_allocation_increase:
                raise RiskRejected("Explicit authorization required to increase allocation")
            if allocation < snap["exposure"] or reserve > account.cash:
                raise RiskRejected("Existing positions or losses prevent this capital reduction")
            policy = session.get(RiskPolicy, 1)
            for field in (
                "trade_fraction",
                "event_fraction",
                "drawdown_fraction",
                "probability_threshold",
                "minimum_roi",
            ):
                setattr(policy, field, getattr(request, field))
            account.allocation, account.reserve = allocation, reserve
            if account.day_pnl <= -account.day_equity * policy.drawdown_fraction:
                account.halted = True
            session.add(
                Audit(timestamp=utcnow(), action="risk_configuration", detail=request.model_dump_json())
            )
        return self.portfolio()

    def halt(self):
        with self.transaction() as session:
            session.get(Account, 1).halted = True
            session.add(
                Audit(
                    timestamp=utcnow(),
                    action="emergency_stop",
                    detail="No pending orders; positions retained",
                )
            )
        return self.portfolio()
