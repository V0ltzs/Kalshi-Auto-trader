"""Append actual equity and immutable settlement evidence in the financial transaction."""

import json

from sqlalchemy import select

from .database import ForecastOutcome, PerformancePoint, TradeContext
from .valuation import aware


def record_equity(session, snap, now, source, force=False):
    last = session.scalar(select(PerformancePoint).order_by(PerformancePoint.id.desc()).limit(1))
    if (
        not force
        and last
        and (now - aware(last.timestamp)).total_seconds() < 60
        and last.equity == snap["equity"]
        and last.marks_complete == snap["marks_complete"]
    ):
        return
    session.add(
        PerformancePoint(
            timestamp=now,
            equity=snap["equity"],
            cash=snap["cash"],
            realized=snap["realized_pnl"],
            unrealized=snap["unrealized_pnl"],
            marks_complete=snap["marks_complete"],
            source=source,
        )
    )


def record_outcome(session, trade, yes_value, evidence):
    if session.get(ForecastOutcome, trade.request_id):
        return
    stored = session.get(TradeContext, trade.request_id)
    context = json.loads(stored.payload) if stored else {}
    forecast = json.loads(trade.forecast)
    session.add(
        ForecastOutcome(
            request_id=trade.request_id,
            payload=json.dumps(
                {
                    "ticker": trade.ticker,
                    "game_id": context.get("game_id"),
                    "outcome_team": context.get("outcome_team"),
                    "league": context.get("league"),
                    "side": trade.side,
                    "model_version": forecast["model_version"],
                    "forecast_timestamp": forecast["timestamp"],
                    "basis": forecast.get("basis"),
                    "probability": context.get("central_probability"),
                    "conservative_probability": context.get("conservative_probability"),
                    "exchange_yes_value": str(yes_value),
                    "settlement_evidence": evidence,
                    "outcome": None,
                    "target_team": None,
                    "score_verification": "Pending verified final sports scores",
                    "profit": str(trade.payout - trade.cost),
                    "realized_roi": str((trade.payout - trade.cost) / trade.cost),
                }
            ),
        )
    )
