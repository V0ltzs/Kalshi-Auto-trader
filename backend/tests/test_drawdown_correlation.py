from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.database import PositionMark
from app.domain import Level, PaperOrderRequest, utcnow
from app.paper import PaperEngine, RiskRejected


def request(market, key, quantity=1000):
    return PaperOrderRequest(
        request_id=key,
        ticker=market.ticker,
        side="yes",
        quantity=quantity,
        limit_price=D(".5"),
        acknowledge_provisional=True,
    )


def fresh_book(market, bid=".5"):
    result = market.model_copy(deep=True)
    result.no_asks = [Level(price=1 - D(bid), quantity=10000)]
    result.yes_bid = D(bid)
    result.observed_at = utcnow()
    return result


def test_unrealized_loss_halts_without_any_settlement(ledger, market, forecast):
    books = {}
    for i in range(8):
        m = fresh_book(market)
        m.ticker = f"KXNFLGAME-RISK-{i}"
        m.event_ticker = f"EVENT-{i}"
        ledger.fill(request(m, f"drawdown-{i}"), m, forecast)
        books[m.ticker] = m
    before = ledger.portfolio()
    assert not before["halted"] and before["realized_pnl"] == 0
    bad = {ticker: fresh_book(m, ".01") for ticker, m in books.items()}
    after = ledger.mark_positions(bad)
    assert (
        after["halted"]
        and after["daily_drawdown_fraction"] >= D(".05")
        and after["unrealized_pnl"] < D("-50")
    )
    assert after["realized_pnl"] == 0 and after["cash"] >= after["reserve"]
    restarted = PaperEngine(ledger.engine, ledger.sessions, D("9999"))
    assert restarted.portfolio()["halted"]
    with pytest.raises(RiskRejected):
        restarted.resume()
    assert len([t for t in restarted.history() if t["status"] == "open"]) == 8


def test_stale_marks_fail_closed_and_halt_persists(ledger, market, forecast):
    m = fresh_book(market)
    trade = ledger.fill(request(m, "stale-mark-order", 1), m, forecast)
    with ledger.transaction() as session:
        session.get(PositionMark, trade["request_id"]).observed_at = utcnow() - timedelta(seconds=61)
    assert not ledger.portfolio()["marks_complete"]
    assert ledger.portfolio()["halted"]
    with pytest.raises(RiskRejected):
        ledger.fill(request(m, "blocked-stale-order", 1), m, forecast)
    assert len(ledger.history()) == 1


def test_correlated_events_share_a_cap_and_do_not_net_hedges(ledger, market, forecast):
    for i in range(3):
        m = fresh_book(market)
        m.ticker = f"KXNFLGAME-CORR-{i}"
        m.event_ticker = f"DIFFERENT-EVENT-{i}"
        m.game_id = "shared-real-game"
        m.correlation_groups = ["game:shared-real-game", "team:NFL:DAL:2026-W43"]
        ledger.fill(request(m, f"correlated-{i}"), m, forecast)
    snap = ledger.portfolio()
    assert snap["correlation_complete"]
    assert snap["group_exposures"]["game:shared-real-game"] <= snap["equity"] * D(".03")
    m.event_ticker = "NEW-EVENT"
    m.ticker = "KXNFLTOTAL-SHARED-45"
    with pytest.raises(RiskRejected):
        ledger.fill(request(m, "correlated-fourth"), m, forecast)
    assert len(ledger.history()) == 3


def test_concurrent_correlated_orders_enforce_combined_limit(ledger, market, forecast):
    def submit(i):
        m = fresh_book(market)
        m.ticker = f"KXNBA-CORRELATED-{i}"
        m.event_ticker = f"DISTINCT-{i}"
        m.game_id = f"game-{i}"
        m.correlation_groups = ["team:NBA:BOS:2026-W43"]
        try:
            return ledger.fill(request(m, f"parallel-correlation-{i}"), m, forecast)
        except RiskRejected:
            return None

    with ThreadPoolExecutor(max_workers=10) as pool:
        trades = list(pool.map(submit, range(20)))
    snap = ledger.portfolio()
    assert 1 <= len([t for t in trades if t]) <= 4
    assert snap["group_exposures"]["team:NBA:BOS:2026-W43"] <= snap["equity"] * D(".03")
    assert snap["cash"] >= snap["reserve"]


def test_marks_consume_shared_depth_once(ledger, market, forecast):
    m = fresh_book(market)
    ledger.fill(request(m, "same-market-lot-1", 5), m, forecast)
    ledger.fill(request(m, "same-market-lot-2", 5), m, forecast)
    m.no_asks = [Level(price=D(".5"), quantity=5)]
    p = ledger.mark_positions({m.ticker: m})
    assert p["liquidation_value"] <= D("2.5")
    assert p["exposure"] > D("5")


def test_next_utc_day_starts_at_previous_marked_equity(ledger, market, forecast, monkeypatch):
    import app.domain as domain_module
    import app.paper as paper_module

    m = fresh_book(market)
    ledger.fill(request(m, "midnight-position", 5), m, forecast)
    before = ledger.portfolio()
    next_day = utcnow() + timedelta(days=1)
    monkeypatch.setattr(paper_module, "utcnow", lambda: next_day)
    monkeypatch.setattr(domain_module, "utcnow", lambda: next_day)
    m.observed_at = next_day
    m.close_time = next_day + timedelta(days=1)
    after = ledger.mark_positions({m.ticker: m})
    assert after["equity"] == before["equity"] and after["daily_pnl"] == 0
    assert after["daily_drawdown"] == 0


def test_opposite_sides_and_sibling_winner_contracts_do_not_reduce_gross_exposure(ledger, market, forecast):
    total = D(0)
    for index, side in enumerate(["yes", "no", "yes"]):
        m = fresh_book(market)
        m.ticker = f"KXNFLGAME-SIBLING-{index}"
        m.game_id = "same-game"
        m.correlation_groups = ["game:same-game", "team:NFL:PHI:2026-W41"]
        req = request(m, f"opposite-exposure-{index}", quantity=10)
        req.side, req.limit_price = side, D(".52")
        total += ledger.fill(req, m, forecast)["cost"]
    p = ledger.portfolio()
    assert p["exposure"] == total and p["group_exposures"]["game:same-game"] == total
    assert p["group_exposures"]["team:NFL:PHI:2026-W41"] == total
