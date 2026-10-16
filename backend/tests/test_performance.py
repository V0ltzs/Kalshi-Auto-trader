from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.database import EquityPoint
from app.domain import PaperOrderRequest, utcnow
from app.performance import maximum_drawdown, performance_report


@pytest.mark.parametrize(
    "values,expected",
    [
        (["1000", "999.9999"], D(".0000001")),
        (["1000", "950", "1200", "1139.9999"], D("60.0001") / D("1200")),
        (["1000", "1100", "1200"], D(0)),
        (["0", "0"], D(0)),
    ],
)
def test_drawdown_decimal_precision(values, expected):
    assert maximum_drawdown(map(D, values)) == expected


def test_missing_history_is_unavailable_not_flat(ledger):
    result = performance_report(ledger)
    assert result["weekly_pnl"] is None and result["monthly_pnl"] is None
    assert result["daily_pnl"] is None and result["win_rate"] is None
    assert result["realized_roi"] is None and result["average_expected_roi"] is None
    assert result["all_time_pnl"] == 0 and result["maximum_drawdown"] == 0
    assert result["performance_type"] == "simulated_paper"


def test_fees_realized_and_unrealized_performance(ledger, market, forecast):
    req = PaperOrderRequest(
        request_id="performance-trade",
        ticker=market.ticker,
        side="yes",
        quantity=2,
        limit_price=D(".5"),
        acknowledge_provisional=True,
    )
    trade = ledger.fill(req, market, forecast)
    open_report = performance_report(ledger)
    assert open_report["total_fees"] == trade["fees"]
    assert open_report["all_time_pnl"] == ledger.portfolio()["equity"] - 1000
    assert open_report["open_positions"] == 1 and open_report["win_rate"] is None
    ledger.settle(req.request_id, "yes")
    result = performance_report(ledger)
    assert result["settled_positions"] == 1 and result["win_rate"] == 1
    assert result["realized_roi"] == (D(2) - trade["cost"]) / trade["cost"]
    assert result["all_time_pnl"] == D(2) - trade["cost"]


def test_missing_marks_do_not_produce_verified_performance(ledger, market, forecast):
    ledger.fill(
        PaperOrderRequest(
            request_id="unmarked-trade",
            ticker=market.ticker,
            side="yes",
            quantity=2,
            limit_price=D(".5"),
            acknowledge_provisional=True,
        ),
        market,
        forecast,
    )
    ledger.mark_positions({})
    result = performance_report(ledger)
    assert result["equity"] is None and result["all_time_pnl"] is None
    assert result["chart"][-1]["equity"] is None and not result["history_complete"]


def test_weekly_requires_covered_boundary_and_no_outages(ledger):
    now = utcnow()
    ledger.now = lambda: now
    with ledger.transaction() as s:
        # One minute observations throughout a full week; no invented runtime history.
        s.add_all(
            [
                EquityPoint(timestamp=now - timedelta(minutes=i), equity=D(1000), complete=True)
                for i in range(7 * 24 * 60, -1, -1)
            ]
        )
    assert performance_report(ledger, "7d")["weekly_pnl"] == 0
    assert performance_report(ledger, "7d")["monthly_pnl"] is None
    with ledger.transaction() as s:
        s.add(EquityPoint(timestamp=now - timedelta(days=2, seconds=30), equity=0, complete=False))
    assert performance_report(ledger)["weekly_pnl"] is None


def test_chart_breaks_at_collection_outage(ledger):
    now = utcnow()
    ledger.now = lambda: now
    with ledger.transaction() as session:
        session.add(EquityPoint(timestamp=now - timedelta(hours=2), equity=1000, complete=True))
    result = performance_report(ledger)
    assert len(result["chart"]) == 3
    assert result["chart"][1]["equity"] is None
