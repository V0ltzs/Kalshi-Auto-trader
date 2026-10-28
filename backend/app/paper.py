"""Transactional paper ledger. Database locks enforce limits across workers/restarts."""

import hashlib
import json
from contextlib import contextmanager
from decimal import Decimal

from sqlalchemy import select, text

from .database import (
    Account,
    Audit,
    BookConsumption,
    BotState,
    EquityDay,
    PaperAttempt,
    PositionGroup,
    PositionMark,
    RiskPolicy,
    Trade,
    TradeContext,
)
from .domain import Forecast, Market, PaperOrderRequest, utcnow
from .finance import conservative_for, eligible, taker_fee
from .records import record_equity, record_outcome
from .valuation import aware, liquidation

D = Decimal


class RiskRejected(ValueError):
    pass


class PaperEngine:
    def __init__(self, engine, sessions, initial_cash: Decimal, clock=None):
        self.engine, self.sessions = engine, sessions
        self.now = clock or (lambda: utcnow())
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
                        day=self.now().date().isoformat(),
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

    def snapshot(self, session, account):
        positions = list(session.scalars(select(Trade).where(Trade.status == "open")))
        exposure = sum((p.cost for p in positions), D(0))
        marked = D(0)
        mark_complete = True
        correlation_complete = True
        groups = {}
        event_exposures = {}
        now = self.now()
        for position in positions:
            mark = session.get(PositionMark, position.request_id)
            if mark and mark.verified and 0 <= (now - aware(mark.observed_at)).total_seconds() <= 60:
                marked += mark.liquidation_value
            else:
                mark_complete = False  # Missing/stale holdings are conservatively valued at zero.
            event_exposures[position.event_ticker] = (
                event_exposures.get(position.event_ticker, D(0)) + position.cost
            )
            stored = session.get(PositionGroup, position.request_id)
            metadata = json.loads(stored.groups) if stored else {"groups": [], "verified": False}
            correlation_complete = correlation_complete and metadata["verified"]
            for group in set(["event:" + position.event_ticker, *metadata["groups"]]):
                groups[group] = groups.get(group, D(0)) + position.cost
        equity = account.cash + marked
        unrealized = marked - exposure
        day = self.now().date().isoformat()
        baseline = session.get(EquityDay, day)
        if baseline is None:
            baseline = EquityDay(day=day, baseline_equity=account.day_equity, high_water=account.day_equity)
            session.add(baseline)
        if mark_complete:
            baseline.high_water = max(baseline.high_water, equity)
        drawdown = max(D(0), baseline.high_water - equity)
        fraction = drawdown / baseline.high_water if baseline.high_water > 0 else D(1)
        policy = session.get(RiskPolicy, 1)
        if not mark_complete or fraction >= policy.drawdown_fraction:
            account.halted = True
        if account.halted:
            from .operations import revoke

            state = session.get(BotState, 1)
            if state and state.enabled:
                revoke(session, now, "Emergency/risk halt active; explicit reset required")
        remaining = max(
            D(0),
            min(
                account.allocation - exposure + min(D(0), account.realized_pnl + unrealized),
                account.cash - account.reserve,
            ),
        )
        return {
            "mode": "paper",
            "live_enabled": False,
            "initial_cash": account.initial_cash,
            "cash": account.cash,
            "allocation": account.allocation,
            "reserve": account.reserve,
            "equity": equity,
            "equity_basis": "executable_liquidation",
            "exposure": exposure,
            "liquidation_value": marked,
            "unrealized_pnl": unrealized,
            "realized_pnl": account.realized_pnl,
            "daily_realized_pnl": account.day_pnl,
            "daily_pnl": equity - baseline.baseline_equity,
            "daily_drawdown": drawdown,
            "daily_drawdown_fraction": fraction,
            "day_high_water": baseline.high_water,
            "marks_complete": mark_complete,
            "correlation_complete": correlation_complete,
            "group_exposures": groups,
            "event_exposures": event_exposures,
            "remaining": remaining,
            "halted": account.halted,
            "open_positions": len(positions),
            "allocation_fraction": account.allocation / account.initial_cash,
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
        }

    def roll_day(self, account, session=None):
        today = self.now().date().isoformat()
        if account.day != today:
            marked = D(0)
            if session is not None:
                for position in session.scalars(select(Trade).where(Trade.status == "open")):
                    mark = session.get(PositionMark, position.request_id)
                    # Last known liquidation value seeds the boundary; stale marks still block trading.
                    marked += mark.liquidation_value if mark and mark.verified else position.cost
            account.day, account.day_pnl = today, D(0)
            account.day_equity = (
                account.cash + marked if session is not None else account.initial_cash + account.realized_pnl
            )

    def portfolio(self):
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account, session)
            return self.snapshot(session, account)

    def mark_positions(self, markets):
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account, session)
            consumed = {}
            for trade in session.scalars(
                select(Trade).where(Trade.status == "open").order_by(Trade.created_at, Trade.request_id)
            ):
                market = markets.get(trade.ticker)
                verified = bool(market and market.fresh(self.now()) and market.fee_verified)
                mark = session.get(PositionMark, trade.request_id)
                value = liquidation(trade, market, consumed) if verified else D(0)
                if mark:
                    mark.liquidation_value, mark.observed_at, mark.verified = (
                        value,
                        market.observed_at if market else self.now(),
                        verified,
                    )
                else:
                    session.add(
                        PositionMark(
                            request_id=trade.request_id,
                            liquidation_value=value,
                            observed_at=market.observed_at if market else self.now(),
                            verified=verified,
                        )
                    )
                if market:
                    meta = {"groups": market.correlation_groups, "verified": bool(market.game_id)}
                    group = session.get(PositionGroup, trade.request_id)
                    if group:
                        group.groups = json.dumps(meta)
                    else:
                        session.add(PositionGroup(request_id=trade.request_id, groups=json.dumps(meta)))
            session.flush()
            snap = self.snapshot(session, account)
            record_equity(session, snap, self.now(), "mark")
            session.add(
                Audit(
                    timestamp=self.now(),
                    action="mark_to_market",
                    detail=json.dumps(
                        {
                            "positions": snap["open_positions"],
                            "complete": snap["marks_complete"],
                            "equity": str(snap["equity"]),
                        }
                    ),
                )
            )
            return snap

    @staticmethod
    def permitted_budget(snapshot, market):
        policy = snapshot["risk_policy"]
        equity = snapshot["equity"]
        budgets = [snapshot["remaining"], equity * policy["trade_fraction"] / (1 + policy["trade_fraction"])]
        for group in set(["event:" + market.event_ticker, *market.correlation_groups]):
            # Size against the worst-case post-trade equity: no correlation hedges are assumed.
            budgets.append(
                (equity * policy["event_fraction"] - snapshot["group_exposures"].get(group, D(0)))
                / (1 + policy["event_fraction"])
            )
        return max(D(0), min(budgets))

    def resume(self):
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account, session)
            snap = self.snapshot(session, account)
            if (
                not snap["marks_complete"]
                or snap["daily_drawdown_fraction"] >= snap["risk_policy"]["drawdown_fraction"]
            ):
                raise RiskRejected("Fresh complete marks and cleared daily drawdown required")
            account.halted = False
            session.add(Audit(timestamp=self.now(), action="paper_resume", detail="User authorized resume"))
        return self.portfolio()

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
            "created_at": aware(trade.created_at),
            "settled_at": aware(trade.settled_at) if trade.settled_at else None,
            "realized_pnl": trade.payout - trade.cost if trade.status == "settled" else None,
            "realized_roi": (trade.payout - trade.cost) / trade.cost if trade.status == "settled" else None,
            "fills": json.loads(trade.fills),
            "forecast": json.loads(trade.forecast),
        }

    def history(self):
        with self.sessions() as session:
            contexts = {c.request_id: json.loads(c.payload) for c in session.scalars(select(TradeContext))}
            return [
                {**self.trade_dict(t), "selection": contexts.get(t.request_id)}
                for t in session.scalars(select(Trade).order_by(Trade.created_at.desc()))
            ]

    def fill(
        self,
        order: PaperOrderRequest,
        market: Market,
        forecast: Forecast,
        *,
        bot_authority=None,
        context=None,
    ):
        fingerprint = hashlib.sha256(order.model_dump_json().encode()).hexdigest()
        with self.sessions() as read_session:
            prior = read_session.get(Trade, order.request_id)
            if prior:
                if prior.fingerprint != fingerprint:
                    raise RiskRejected("Request ID was already used for a different order")
                return self.trade_dict(prior)
        # Persist critical valuation/drawdown halts even when the subsequent order is rejected.
        self.portfolio()
        with self.transaction() as session:
            duplicate = session.get(Trade, order.request_id)
            if duplicate:
                if duplicate.fingerprint != fingerprint:
                    raise RiskRejected("Request ID was already used for a different order")
                return self.trade_dict(duplicate)
            account = session.get(Account, 1)
            self.roll_day(account, session)
            if account.halted:
                raise RiskRejected("Emergency stop or daily loss halt is active")
            attempt = session.get(PaperAttempt, order.request_id)
            if context and context.get("champion_generation") is not None:
                from .learning.schema import Champion

                champion = session.scalar(
                    select(Champion).where(Champion.league == market.league).with_for_update()
                )
                if (
                    not champion
                    or champion.version != forecast.model_version
                    or champion.generation != context["champion_generation"]
                ):
                    raise RiskRejected("Champion changed before atomic fill; stale model request rejected")
            if attempt and attempt.status != "pending":
                raise RiskRejected("Paper request was cancelled or already completed")
            if bot_authority:
                state = session.get(BotState, 1)
                if (
                    not state
                    or not state.enabled
                    or (state.owner, state.generation) != bot_authority
                    or aware(state.lease_until) <= self.now()
                    or not attempt
                    or (attempt.owner, attempt.generation) != bot_authority
                ):
                    raise RiskRejected("Automatic paper authority revoked; no fill")
                if session.scalar(select(Trade.request_id).where(Trade.ticker == market.ticker).limit(1)):
                    raise RiskRejected("Automatic doubling down or repeat market entry is prohibited")
                if (
                    forecast.basis != "independent-sports"
                    or not market.rules_verified
                    or not market.game_id
                    or not market.outcome_team
                    or not market.correlation_groups
                    or market.market_type != "binary"
                    or market.notional_value != 1
                ):
                    raise RiskRejected(
                        "Independent game forecast, verified winner rules and correlation required"
                    )
                reasons = eligible(market, forecast, order.side, self.now())
                if reasons:
                    raise RiskRejected("; ".join(reasons))
            if not market.fee_verified:
                raise RiskRejected("Verified market fee schedule required")
            if order.ticker != market.ticker or not market.fresh(self.now()):
                raise RiskRejected("Fresh matching open market required")
            if forecast.provisional and not order.acknowledge_provisional:
                raise RiskRejected("Explicit acknowledgement of provisional manual paper experiment required")
            snap = self.snapshot(session, account)
            policy = session.get(RiskPolicy, 1)
            if snap["daily_drawdown_fraction"] >= policy.drawdown_fraction or not snap["marks_complete"]:
                raise RiskRejected("Daily drawdown limit or stale portfolio valuation")
            if bot_authority and not snap["correlation_complete"]:
                raise RiskRejected("Portfolio correlation metadata incomplete")
            budget = self.permitted_budget(snap, market)
            levels = market.yes_asks if order.side == "yes" else market.no_asks
            quantity, cost, fees, fills, consumption = 0, D(0), D(0), [], []
            # Walk actual executable order book levels; partial fill at the risk/liquidity limit.
            for level in sorted(levels, key=lambda x: x.price):
                if level.price > order.limit_price or quantity >= order.quantity:
                    break
                key = hashlib.sha256(
                    f"{market.ticker}:{order.side}:{market.observed_at.isoformat()}:{level.price}".encode()
                ).hexdigest()
                consumed = session.get(BookConsumption, key) if context else None
                maximum = min(
                    max(0, level.quantity - (consumed.quantity if consumed else 0)), order.quantity - quantity
                )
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
                    if context:
                        consumption.append((key, consumed, low))
                if low < maximum:
                    break
            if not quantity:
                raise RiskRejected("No fill allowed by executable liquidity, limit price, and risk limits")
            p = conservative_for(forecast, order.side)
            expected_roi = (p * quantity - cost) / cost
            if bot_authority and (p < policy.probability_threshold or expected_roi < policy.minimum_roi):
                raise RiskRejected("Actual aggregate fill fails conservative probability or net ROI gate")
            for key, consumed, amount in consumption:
                if consumed:
                    consumed.quantity += amount
                else:
                    session.add(BookConsumption(key=key, quantity=amount))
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
                created_at=self.now(),
                status="open",
                payout=0,
                forecast=forecast.model_dump_json(),
                fills=json.dumps(fills),
            )
            session.add(trade)
            if context:
                central = (
                    forecast.calibrated_probability
                    if order.side == "yes"
                    else forecast.no_calibrated_probability
                )
                context = {
                    **context,
                    "game_id": market.game_id,
                    "outcome_team": market.outcome_team,
                    "league": market.league,
                    "rules_sha256": hashlib.sha256(market.rules.encode()).hexdigest(),
                    "execution_quote": market.model_dump(mode="json"),
                    "expected_roi": str(expected_roi),
                    "conservative_probability": str(p),
                    "central_probability": str(central) if central is not None else None,
                    "average_fill_price": str((cost - fees) / quantity),
                    "slippage": str((cost - fees) / quantity - D(context["decision_price"])),
                    "rationale": forecast.factors,
                }
                session.add(TradeContext(request_id=order.request_id, payload=json.dumps(context)))
            if attempt:
                attempt.status = "filled" if quantity == order.quantity else "partial"
                attempt.completed_at, attempt.reason = self.now(), "Unfilled remainder cancelled (paper IOC)"
            session.add(Audit(timestamp=self.now(), action="paper_fill", detail=order.request_id))
            session.flush()
            session.add(
                PositionMark(
                    request_id=trade.request_id,
                    liquidation_value=liquidation(trade, market),
                    observed_at=market.observed_at,
                    verified=True,
                )
            )
            session.add(
                PositionGroup(
                    request_id=trade.request_id,
                    groups=json.dumps(
                        {"groups": market.correlation_groups, "verified": bool(market.game_id)}
                    ),
                )
            )
            session.flush()
            consumed = {}
            for held in session.scalars(
                select(Trade)
                .where(Trade.status == "open", Trade.ticker == market.ticker)
                .order_by(Trade.created_at, Trade.request_id)
            ):
                session.get(PositionMark, held.request_id).liquidation_value = liquidation(
                    held, market, consumed
                )
            session.flush()
            record_equity(session, self.snapshot(session, account), self.now(), "fill", force=True)
            return self.trade_dict(trade)

    def settle(self, request_id: str, winning_side: str):
        if winning_side not in {"yes", "no"}:
            raise RiskRejected("Binary verified outcome required")
        return self.settle_value(request_id, D(1) if winning_side == "yes" else D(0))

    def settle_value(self, request_id: str, yes_value: Decimal, *, settlement_evidence=None):
        if not yes_value.is_finite() or not 0 <= yes_value <= 1:
            raise RiskRejected("Verified settlement value between zero and one required")
        with self.transaction() as session:
            account = session.get(Account, 1)
            self.roll_day(account, session)
            trade = session.get(Trade, request_id)
            if not trade:
                raise RiskRejected("Unknown paper trade")
            payout = D(trade.quantity) * (yes_value if trade.side == "yes" else 1 - yes_value)
            if trade.status == "settled":
                if trade.payout != payout:
                    raise RiskRejected("Conflicting settlement cannot overwrite a settled paper trade")
                return self.trade_dict(trade)
            account.cash += payout
            pnl = payout - trade.cost
            account.realized_pnl += pnl
            account.day_pnl += pnl
            trade.status, trade.payout, trade.settled_at = "settled", payout, self.now()
            session.flush()
            record_outcome(session, trade, yes_value, settlement_evidence)
            record_equity(session, self.snapshot(session, account), self.now(), "settlement", force=True)
            session.add(Audit(timestamp=self.now(), action="paper_settlement", detail=request_id))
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
            session.flush()
            self.snapshot(session, account)
            session.add(
                Audit(timestamp=self.now(), action="risk_configuration", detail=request.model_dump_json())
            )
        return self.portfolio()

    def halt(self):
        with self.transaction() as session:
            session.get(Account, 1).halted = True
            from .operations import revoke

            revoke(session, self.now(), "Emergency/risk halt active; explicit reset required")
            session.add(
                Audit(
                    timestamp=self.now(),
                    action="emergency_stop",
                    detail="Pending paper requests cancelled; positions retained",
                )
            )
        return self.portfolio()
