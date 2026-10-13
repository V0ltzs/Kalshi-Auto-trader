from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.domain import Level, PaperOrderRequest, utcnow
from app.paper import PaperEngine, RiskRejected


def order(market, key="test-order-1", quantity=10, side="yes", price=".50", ack=True):
    return PaperOrderRequest(
        request_id=key,
        ticker=market.ticker,
        side=side,
        quantity=quantity,
        limit_price=D(price),
        acknowledge_provisional=ack,
    )


def test_allocation_reserve_and_restart(ledger):
    p = ledger.portfolio()
    assert p["allocation"] == D(700) and p["reserve"] == D(300)
    restarted = PaperEngine(ledger.engine, ledger.sessions, D(9999))
    assert restarted.portfolio()["initial_cash"] == D(1000)


def test_fill_cost_idempotency_and_recovery(ledger, market, forecast):
    req = order(market)
    trade = ledger.fill(req, market, forecast)
    assert trade["quantity"] == 10 and trade["fees"] == D(".18") and trade["cost"] == D("5.18")
    assert ledger.portfolio()["cash"] == D("994.82")
    restarted = PaperEngine(ledger.engine, ledger.sessions, D(1000))
    assert restarted.fill(req, market, forecast)["request_id"] == req.request_id
    assert len(restarted.history()) == 1
    with pytest.raises(RiskRejected, match="different order"):
        restarted.fill(order(market, quantity=1), market, forecast)


def test_partial_fills_slippage_and_liquidity(ledger, market, forecast):
    market.yes_asks = [Level(price=D(".5"), quantity=2), Level(price=D(".6"), quantity=3)]
    trade = ledger.fill(order(market, quantity=10, price=".65"), market, forecast)
    assert trade["quantity"] == 5
    assert len(trade["fills"]) == 2
    assert trade["cost"] == D("2.90")


def test_per_trade_and_event_exposure(ledger, market, forecast):
    trade = ledger.fill(order(market, quantity=10000), market, forecast)
    assert trade["cost"] <= D(10)
    ledger.fill(order(market, "test-order-2", quantity=10000), market, forecast)
    ledger.fill(order(market, "test-order-3", quantity=10000), market, forecast)
    with pytest.raises(RiskRejected):
        ledger.fill(order(market, "test-order-4", quantity=10000), market, forecast)
    assert ledger.portfolio()["exposure"] <= D(30)


def test_concurrent_orders_cannot_spend_reserve(ledger, market, forecast):
    # A zero-spread book isolates allocation concurrency from the separate drawdown tests.
    market.no_asks = [Level(price=D(".50"), quantity=1000)]
    market.yes_bid = D(".50")

    # A fresh event for each order allows allocation and reserve limits to be exercised.
    def submit(i):
        m = market.model_copy(deep=True)
        m.event_ticker = f"GAME-{i}"
        m.ticker = f"KXNFLGAME-{i}-HOME"
        try:
            return ledger.fill(order(m, f"concurrent-{i}", 1000), m, forecast)
        except RiskRejected:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(submit, range(100)))
    p = ledger.portfolio()
    assert len([x for x in results if x]) > 60
    assert D(0) <= p["exposure"] <= D(700)
    assert p["cash"] >= D(300)
    assert p["remaining"] < D(".52")


def test_concurrent_duplicate_order(ledger, market, forecast):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: ledger.fill(order(market), market, forecast), range(8)))
    assert len(results) == 8 and len(ledger.history()) == 1


def test_loss_decreases_budget_profit_does_not_expand_it(ledger, market, forecast):
    trade = ledger.fill(order(market), market, forecast)
    ledger.settle(trade["request_id"], "no")
    assert ledger.portfolio()["remaining"] == D(700) - trade["cost"]
    market.event_ticker = "NEW-EVENT"
    win = ledger.fill(order(market, "winning-order"), market, forecast)
    ledger.settle(win["request_id"], "yes")
    assert ledger.portfolio()["allocation"] == D(700)
    assert ledger.portfolio()["remaining"] <= D(700)
    cash = ledger.portfolio()["cash"]
    ledger.settle(win["request_id"], "yes")
    assert ledger.portfolio()["cash"] == cash


def test_existing_positions_retained_and_counted(ledger, market, forecast):
    old = ledger.fill(order(market), market, forecast)
    restarted = PaperEngine(ledger.engine, ledger.sessions, D(1000))
    assert restarted.portfolio()["exposure"] == old["cost"]
    restarted.halt()
    assert restarted.history()[0]["status"] == "open"
    assert restarted.portfolio()["cash"] == D(1000) - old["cost"]


def test_halt_stale_limit_and_ack(ledger, market, forecast):
    with pytest.raises(RiskRejected, match="acknowledgement"):
        ledger.fill(order(market, ack=False), market, forecast)
    with pytest.raises(RiskRejected, match="No fill"):
        ledger.fill(order(market, price=".49"), market, forecast)
    market.observed_at = utcnow() - timedelta(seconds=61)
    with pytest.raises(RiskRejected, match="Fresh"):
        ledger.fill(order(market), market, forecast)
    market.observed_at = utcnow()
    ledger.halt()
    with pytest.raises(RiskRejected, match="halt"):
        ledger.fill(order(market), market, forecast)


def test_daily_loss_halts_and_survives_restart(ledger, market, forecast):
    for i in range(7):
        market.event_ticker = f"GAME-{i}"
        market.ticker = f"KXNFLGAME-{i}-HOME"
        try:
            t = ledger.fill(order(market, f"loss-order-{i}", 1000), market, forecast)
            ledger.settle(t["request_id"], "no")
        except RiskRejected:
            break
    assert ledger.portfolio()["daily_pnl"] <= D(-50)
    assert ledger.portfolio()["halted"]
    restarted = PaperEngine(ledger.engine, ledger.sessions, D(1000))
    assert restarted.portfolio()["halted"]


def test_no_side_and_fee_multiplier(ledger, market, forecast):
    market.fee_multiplier = D(2)
    t = ledger.fill(order(market, side="no", price=".55"), market, forecast)
    assert t["fees"] == D(".35")
    assert t["cost"] == D("5.55")
    ledger.settle(t["request_id"], "no")
    assert ledger.portfolio()["cash"] == D("1004.45")


def test_configurable_risk_limits_persist_and_require_explicit_increase(ledger, market, forecast):
    from app.domain import RiskPolicyRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RiskPolicyRequest(allocation_fraction=D(".71"))
    with pytest.raises(ValidationError):
        RiskPolicyRequest(trade_fraction=D(".02"))
    config = RiskPolicyRequest(allocation_fraction=D(".50"), trade_fraction=D(".005"))
    p = ledger.configure(config)
    assert p["reserve"] == D("500") and p["allocation"] == D("500")
    with pytest.raises(RiskRejected, match="authorization"):
        ledger.configure(RiskPolicyRequest())
    trade = ledger.fill(order(market, quantity=1000), market, forecast)
    assert trade["cost"] <= D("5")
    restarted = PaperEngine(ledger.engine, ledger.sessions, D("1000"))
    assert restarted.portfolio()["risk_policy"]["trade_fraction"] == D(".005")
    p = ledger.configure(RiskPolicyRequest(authorize_allocation_increase=True))
    assert p["allocation"] == D("700") and p["reserve"] == D("300")


def test_unverified_fees_reject_paper_fills(ledger, market, forecast):
    market.fee_verified = False
    with pytest.raises(RiskRejected, match="fee schedule"):
        ledger.fill(order(market), market, forecast)
