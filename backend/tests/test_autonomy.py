import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.control import TradingController
from app.database import TradingControl
from app.domain import Forecast, PaperOrderRequest, utcnow
from app.paper import RiskRejected
from app.scanner import Scanner
from app.strategy import AutoPaperTrader


def validated():
    return Forecast(
        raw_probability=D(".98"),
        calibrated_probability=D(".98"),
        conservative_probability=D(".97"),
        uncertainty=D(".01"),
        data_quality=99,
        model_version="TEST-ONLY",
        validated=True,
        provisional=False,
        factors=["Fixture"],
    )


def order(market, key="automatic-order-test"):
    return PaperOrderRequest(
        request_id=key, ticker=market.ticker, side="yes", quantity=2, limit_price=D(".50")
    )


def test_start_stop_restart_preserves_halt(ledger):
    control = TradingController(ledger)
    assert not control.status()["enabled"]
    control.change(True)
    ticket = control.ticket()
    control.change(True)
    assert control.ticket() == ticket
    control.change(False)
    assert not control.status()["enabled"] and control.ticket() != ticket
    control.change(True)
    ledger.halt()
    assert not control.status()["enabled"]
    restarted = TradingController(ledger)
    assert not restarted.status()["enabled"] and ledger.portfolio()["halted"]
    with pytest.raises(RiskRejected):
        restarted.change(True)


def test_restart_fences_previous_process(ledger, market):
    first = TradingController(ledger)
    first.change(True)
    ticket = first.ticket()
    second = TradingController(ledger)
    second.change(True)
    with pytest.raises(RiskRejected):
        ledger.fill(order(market), market, validated(), ticket=ticket, automatic=True)
    assert not first.beat()
    assert ledger.history() == []


@pytest.mark.parametrize("transition", ["stop", "restart", "emergency"])
async def test_off_during_inflight_order(ledger, market, transition):
    control = TradingController(ledger)
    control.change(True)
    preparing, release = asyncio.Event(), asyncio.Event()

    class WaitingBook:
        async def executable_market(self, ticker):
            preparing.set()
            await release.wait()
            return market

    task = asyncio.create_task(
        AutoPaperTrader(WaitingBook(), ledger, control=control).cycle([market], {market.ticker: validated()})
    )
    await asyncio.wait_for(preparing.wait(), 2)
    if transition == "stop":
        control.change(False)
    elif transition == "restart":
        new = TradingController(ledger)
        new.change(True)
    else:
        ledger.halt()
    release.set()
    assert await task == [] and ledger.history() == []


def test_manual_preparation_is_invalidated_by_stop(ledger, market, forecast):
    control = TradingController(ledger)
    ticket = control.ticket()
    control.change(False)
    req = order(market)
    req.acknowledge_provisional = True
    with pytest.raises(RiskRejected):
        ledger.fill(req, market, forecast, ticket=ticket)


def test_stale_heartbeat_requires_new_start(ledger, market):
    control = TradingController(ledger)
    control.change(True)
    with ledger.transaction() as s:
        s.get(TradingControl, 1).heartbeat = utcnow() - timedelta(seconds=31)
    with pytest.raises(RiskRejected):
        ledger.fill(order(market), market, validated(), ticket=control.ticket(), automatic=True)
    control.beat()
    assert not control.status()["enabled"]
    control.change(True)
    assert control.status()["enabled"]


def test_concurrent_automatic_market_exposure_is_once(ledger, market):
    control = TradingController(ledger)
    control.change(True)
    ticket = control.ticket()

    def submit(index):
        try:
            return ledger.fill(
                order(market, f"parallel-auto-{index}"), market, validated(), ticket=ticket, automatic=True
            )
        except RiskRejected:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(submit, range(12)))
    assert sum(r is not None for r in results) == 1
    snap = ledger.portfolio()
    assert snap["cash"] >= snap["reserve"] and snap["exposure"] <= snap["equity"] * D(".01")


def test_duplicate_request_returns_original_fill(ledger, market):
    control = TradingController(ledger)
    control.change(True)
    req = order(market)
    one = ledger.fill(req, market, validated(), ticket=control.ticket(), automatic=True)
    control.change(False)
    two = ledger.fill(req, market, validated(), ticket=control.ticket(), automatic=True)
    assert one["request_id"] == two["request_id"] and len(ledger.history()) == 1


@pytest.mark.parametrize("failure", ["stale", "price", "fees", "probability"])
def test_final_transaction_revalidates_execution(ledger, market, failure):
    f = validated()
    req = order(market)
    if failure == "stale":
        market.observed_at -= timedelta(seconds=61)
    elif failure == "price":
        market.yes_asks[0].price = D(".99")
    elif failure == "fees":
        market.fee_verified = False
    else:
        f.conservative_probability = D(".949999")
    with pytest.raises(RiskRejected):
        ledger.fill(req, market, f, automatic=True)
    assert ledger.history() == []


async def test_worker_without_browser_retries_and_shutdown(ledger, market):
    class Client:
        def __init__(self):
            self.calls = 0

        async def scan(self):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("temporary failure fixture")
            return [market]

    client = Client()
    control = TradingController(ledger)
    scanner = Scanner(client, ledger.sessions, ledger, 0.01, control=control)
    scanner.start()
    try:
        async with asyncio.timeout(3):
            while scanner.scans < 2:
                await asyncio.sleep(0.01)
        assert ledger.portfolio()["halted"] and not control.status()["enabled"]
        assert scanner.status()["worker_active"]
    finally:
        await scanner.shutdown()
    assert not scanner.running and scanner.task is None and scanner.mark_task is None


def test_automatic_cannot_omit_existing_authorization(ledger, market):
    TradingController(ledger)
    with pytest.raises(RiskRejected):
        ledger.fill(order(market), market, validated(), automatic=True)


async def test_repriced_execution_is_rejected_when_edge_disappears(ledger, market):
    class PriceMoved:
        async def executable_market(self, ticker):
            book = market.model_copy(deep=True)
            book.yes_ask = D(".97")
            book.yes_bid = D(".96")
            book.yes_asks[0].price = D(".97")
            return book

    assert await AutoPaperTrader(PriceMoved(), ledger).cycle([market], {market.ticker: validated()}) == []
    assert ledger.history() == []


def test_partial_fill_includes_fees_at_actual_quantity(ledger, market):
    market.yes_asks[0].quantity = 1
    req = order(market)
    req.quantity = 20
    result = ledger.fill(req, market, validated(), automatic=True)
    assert result["quantity"] == 1 and result["requested_quantity"] == 20
    assert result["cost"] == D(".5") + result["fees"]
    assert result["fees"] > 0


def test_valuation_halt_revokes_authorization_even_after_explicit_resume(ledger, market):
    control = TradingController(ledger)
    control.change(True)
    market.game_id = "verified-fixture-game"
    ledger.fill(order(market), market, validated(), ticket=control.ticket(), automatic=True)
    ledger.mark_positions({})
    assert not control.status()["authorized"]
    ledger.mark_positions({market.ticker: market})
    ledger.resume()
    assert not control.status()["enabled"]


def test_stop_from_replaced_backend_still_revokes_active_owner(ledger):
    first = TradingController(ledger)
    second = TradingController(ledger)
    second.change(True)
    first.change(False)
    assert not second.status()["enabled"]
    with pytest.raises(RiskRejected):
        first.change(True)
