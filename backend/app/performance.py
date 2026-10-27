"""Observed simulated performance; missing period history is never invented."""

import json
from datetime import timedelta
from decimal import Decimal as D

from sqlalchemy import Float, Integer, case, cast, func, or_, select

from .database import ForecastOutcome, PerformancePoint
from .ml.evaluation import binomial_interval
from .valuation import aware


class PerformanceService:
    def __init__(self, paper):
        self.paper = paper

    def report(self, window="24h"):
        if window not in {"24h", "7d", "30d", "all"}:
            raise ValueError("24h, 7d, 30d or all required")
        snap, trades, now = self.paper.portfolio(), self.paper.history(), self.paper.now()
        settled = [t for t in trades if t["status"] == "settled"]
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        starts = {"daily": day, "weekly": day - timedelta(days=day.weekday()), "monthly": day.replace(day=1)}
        periods = {}
        with self.paper.sessions() as session:
            first = session.scalar(
                select(PerformancePoint).order_by(PerformancePoint.timestamp, PerformancePoint.id).limit(1)
            )
            for name, start in starts.items():
                anchor = session.scalar(
                    select(PerformancePoint)
                    .where(PerformancePoint.timestamp <= start)
                    .order_by(PerformancePoint.timestamp.desc(), PerformancePoint.id.desc())
                    .limit(1)
                )
                covered = bool(
                    anchor
                    and anchor.marks_complete
                    and 0 <= (start - aware(anchor.timestamp)).total_seconds() <= 60
                )
                periods[name] = {
                    "starts_at": start,
                    "profit": snap["daily_pnl"]
                    if name == "daily"
                    else snap["equity"] - anchor.equity
                    if covered
                    else None,
                    "realized_profit": sum(
                        (t["payout"] - t["cost"] for t in settled if t["settled_at"] >= start), D(0)
                    ),
                    "coverage": "Persisted UTC-day ledger baseline (may approximate midnight)"
                    if name == "daily"
                    else "Observed boundary within 60 seconds"
                    if covered
                    else "Insufficient recorded equity at period boundary",
                }
            # Select the maximum ratio in SQL, then divide original Decimal amounts
            # in Python. Numeric(20,4) inference must never round the ratio to 4 places.
            peak = func.max(PerformancePoint.equity).over(
                order_by=(PerformancePoint.timestamp, PerformancePoint.id)
            )
            running = select(
                PerformancePoint.equity.label("equity"),
                case((peak < snap["initial_cash"], snap["initial_cash"]), else_=peak).label("peak"),
            ).subquery()
            worst = session.execute(
                select(running.c.peak, running.c.equity)
                .order_by(
                    (cast(running.c.peak - running.c.equity, Float) / cast(running.c.peak, Float)).desc()
                )
                .limit(1)
            ).first()
            max_dd = (worst[0] - worst[1]) / worst[0] if worst else D(0)
            all_peak = session.scalar(select(func.max(PerformancePoint.equity))) or snap["initial_cash"]
            current_peak = max(all_peak, snap["initial_cash"], snap["equity"])
            max_dd = max(max_dd, (current_peak - snap["equity"]) / current_peak)
            chart = self.chart(session, now, window, first)
            outcomes = [json.loads(r.payload) for r in session.scalars(select(ForecastOutcome))]
        unique = {}
        for row in sorted(outcomes, key=lambda r: r["forecast_timestamp"]):
            if row.get("outcome") is not None and row.get("probability") is not None:
                unique.setdefault((row["game_id"], row["target_team"], row["model_version"]), row)
        verified = list(unique.values())
        models = {}
        for row in verified:
            models.setdefault(row["model_version"], []).append(row)
        expected = [
            D(t["selection"]["expected_roi"])
            for t in trades
            if t.get("selection") and t["selection"].get("kind") == "automatic"
        ]
        cost = sum((t["cost"] for t in settled), D(0))
        pnl = sum((t["payout"] - t["cost"] for t in settled), D(0))
        return {
            "mode": "paper",
            "live_enabled": False,
            "simulated": True,
            "profitability_supported": False,
            "starting_balance": snap["initial_cash"],
            "current_balance": snap["equity"],
            "virtual_cash": snap["cash"],
            "allocation": snap["allocation"],
            "protected_reserve": snap["reserve"],
            "available_capital": snap["remaining"],
            "total_profit": snap["equity"] - snap["initial_cash"],
            "realized_profit": snap["realized_pnl"],
            "unrealized_profit": snap["unrealized_pnl"],
            "periods": periods,
            "total_losses": sum((max(D(0), t["cost"] - t["payout"]) for t in settled), D(0)),
            "win_rate": sum(t["payout"] > t["cost"] for t in settled) / len(settled) if settled else None,
            "win_rate_definition": "Profitable settled paper trades / settled paper trades, after fees",
            "trades": len(trades),
            "open_positions": len(trades) - len(settled),
            "settled_positions": len(settled),
            "automatic_trades": sum(
                bool(t.get("selection") and t["selection"].get("kind") == "automatic") for t in trades
            ),
            "average_expected_roi": sum(expected, D(0)) / len(expected) if expected else None,
            "expected_roi_samples": len(expected),
            "realized_roi": pnl / cost if cost else None,
            "realized_roi_definition": "Settled virtual P&L / settled cost including entry fees",
            "maximum_drawdown": max_dd,
            "total_fees": sum((t["fees"] for t in trades), D(0)),
            "marks_complete": snap["marks_complete"],
            "chart": chart,
            "chart_window": window,
            "equity_history_starts_at": aware(first.timestamp) if first else None,
            "history_gap": "Charts show recorded observations only; no earlier or intraperiod prices are invented",
            "model_evaluation": {
                "unique_game_predictions": len(verified),
                "win_rate_95": binomial_interval(sum(r["outcome"] for r in verified), len(verified)),
                "settlements_waiting_for_verified_scores": sum(r.get("outcome") is None for r in outcomes),
                "models": [
                    {
                        "model_version": version,
                        "games": len(rows),
                        "brier": sum((float(r["probability"]) - r["outcome"]) ** 2 for r in rows) / len(rows),
                        "calibration_gap": sum(r["outcome"] - float(r["probability"]) for r in rows)
                        / len(rows),
                        "high_probability_errors": sum(
                            float(r["probability"]) >= 0.9 and not r["outcome"] for r in rows
                        ),
                    }
                    for version, rows in models.items()
                ],
            },
        }

    @staticmethod
    def chart(session, now, window, first):
        if first is None:
            return []
        seconds = {"24h": 86400, "7d": 604800, "30d": 2592000}.get(window)
        start = now - timedelta(seconds=seconds) if seconds else aware(first.timestamp)
        width = max(1, int((now - start).total_seconds() / 240))
        stamp = (
            func.strftime("%s", PerformancePoint.timestamp)
            if session.bind.dialect.name == "sqlite"
            else func.extract("epoch", PerformancePoint.timestamp)
        )
        bucket = cast(cast(stamp, Integer) / width, Integer)
        ranks = select(
            PerformancePoint.id.label("id"),
            func.row_number().over(partition_by=bucket, order_by=PerformancePoint.id).label("first"),
            func.row_number().over(partition_by=bucket, order_by=PerformancePoint.id.desc()).label("last"),
            func.row_number()
            .over(partition_by=bucket, order_by=(PerformancePoint.equity, PerformancePoint.id))
            .label("low"),
            func.row_number()
            .over(partition_by=bucket, order_by=(PerformancePoint.equity.desc(), PerformancePoint.id))
            .label("high"),
        )
        ranks = ranks.where(PerformancePoint.timestamp >= start).subquery()
        points = session.scalars(
            select(PerformancePoint)
            .join(ranks, ranks.c.id == PerformancePoint.id)
            .where(or_(ranks.c.first == 1, ranks.c.last == 1, ranks.c.low == 1, ranks.c.high == 1))
            .order_by(PerformancePoint.timestamp, PerformancePoint.id)
        )
        return [
            {
                "timestamp": aware(p.timestamp),
                "equity": p.equity,
                "realized_profit": p.realized,
                "unrealized_profit": p.unrealized,
                "marks_complete": p.marks_complete,
            }
            for p in points
        ]
