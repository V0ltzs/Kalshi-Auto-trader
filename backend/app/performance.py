"""Observed paper equity only: unknown history is never replaced with flat returns."""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from .database import EquityPoint
from .domain import Forecast
from .finance import conservative_for
from .valuation import aware

D = Decimal


def maximum_drawdown(equities):
    peak, worst = D(0), D(0)
    for equity in equities:
        peak = max(peak, equity)
        if peak > 0:
            worst = max(worst, (peak - equity) / peak)
    return worst


def performance_report(paper, period="24h"):
    snap = paper.portfolio()
    now = paper.now()
    with paper.sessions() as session:
        points = list(session.scalars(select(EquityPoint).order_by(EquityPoint.timestamp, EquityPoint.id)))
    trades = paper.history()
    settled = [t for t in trades if t["status"] == "settled"]
    settled_cost = sum((t["cost"] for t in settled), D(0))
    rois = [
        (conservative_for(Forecast.model_validate(t["forecast"]), t["side"]) * t["quantity"] - t["cost"])
        / t["cost"]
        for t in trades
        if t["cost"] > 0
    ]

    def change_since(boundary):
        before = [p for p in points if aware(p.timestamp) <= boundary]
        if not snap["marks_complete"] or not before:
            return None
        base = before[-1]
        if not base.complete or (boundary - aware(base.timestamp)).total_seconds() > 120:
            return None
        # A missing valuation or collection outage makes a continuous period unverified.
        window = [p for p in points if aware(p.timestamp) >= aware(base.timestamp)]
        if any(not p.complete for p in window) or any(
            (aware(b.timestamp) - aware(a.timestamp)).total_seconds() > 120
            for a, b in zip(window, window[1:], strict=False)
        ):
            return None
        return snap["equity"] - base.equity

    duration = {"24h": 1, "7d": 7, "30d": 30}.get(period)
    chart = [p for p in points if duration is None or aware(p.timestamp) >= now - timedelta(days=duration)]
    # Bound the response while preserving endpoints. Calculations use the complete series.
    stride = max(1, (len(chart) + 1498) // 1499)
    sampled = chart[::stride]
    if chart and (not sampled or sampled[-1].id != chart[-1].id):
        sampled.append(chart[-1])
    chart_rows = []
    previous = None
    for point in sampled:
        if previous:
            between = [
                p for p in chart if aware(previous.timestamp) < aware(p.timestamp) < aware(point.timestamp)
            ]
            path = [previous, *between, point]
            if any(not p.complete for p in path) or any(
                (aware(b.timestamp) - aware(a.timestamp)).total_seconds() > 120
                for a, b in zip(path, path[1:], strict=False)
            ):
                chart_rows.append(
                    {
                        "timestamp": aware(previous.timestamp) + timedelta(microseconds=1),
                        "equity": None,
                        "complete": False,
                    }
                )
        chart_rows.append(
            {
                "timestamp": point.timestamp,
                "equity": point.equity if point.complete else None,
                "complete": point.complete,
            }
        )
        previous = point
    complete = [p.equity for p in points if p.complete]
    return {
        "performance_type": "simulated_paper",
        "live_enabled": False,
        "starting_portfolio": snap["initial_cash"],
        "virtual_balance": snap["cash"],
        "equity": snap["equity"] if snap["marks_complete"] else None,
        "reserve": snap["reserve"],
        "available_capital": snap["remaining"],
        "daily_pnl": change_since(now.replace(hour=0, minute=0, second=0, microsecond=0)),
        "weekly_pnl": change_since(now - timedelta(days=7)),
        "monthly_pnl": change_since(now - timedelta(days=30)),
        "all_time_pnl": snap["equity"] - snap["initial_cash"] if snap["marks_complete"] else None,
        "win_rate": D(sum(t["payout"] > t["cost"] for t in settled)) / len(settled) if settled else None,
        "number_of_trades": len(trades),
        "open_positions": len(trades) - len(settled),
        "settled_positions": len(settled),
        "total_fees": sum((t["fees"] for t in trades), D(0)),
        "average_expected_roi": sum(rois, D(0)) / len(rois) if rois else None,
        "realized_roi": snap["realized_pnl"] / settled_cost if settled_cost else None,
        "maximum_drawdown": maximum_drawdown(complete) if complete else None,
        "drawdown_basis": "Observed complete liquidation equity since recording began; gaps excluded",
        "history_since": points[0].timestamp if points else None,
        "history_complete": all(p.complete for p in points)
        and all(
            (aware(b.timestamp) - aware(a.timestamp)).total_seconds() <= 120
            for a, b in zip(points, points[1:], strict=False)
        ),
        "period": period,
        "chart": chart_rows,
    }
