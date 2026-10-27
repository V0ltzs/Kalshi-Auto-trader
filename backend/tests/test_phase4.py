"""Synthetic safety fixtures only. These tests are not strategy performance evidence."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import httpx
import pytest
from app.config import Settings
from app.database import BotState, ForecastOutcome, PaperAttempt, PerformancePoint, Trade
from app.domain import Forecast, Level, PaperOrderRequest, utcnow
from app.execution import PaperExecution
from app.fee_verification import FeeVerifier
from app.kalshi import DataUnavailable
from app.main import create_app
from app.operations import BotController
from app.paper import RiskRejected
from app.performance import PerformanceService
from app.research.archive import EvidenceArchive
from app.scanner import Scanner
from app.settlement import SettlementService
from app.sports.store import SportsStore
from app.sports.types import Game
from app.workers import WorkerSuite
from fastapi.testclient import TestClient
from sqlalchemy import select

TOKEN = "phase4-synthetic-control-token-long-enough"


def settings(**kwargs):
    return Settings(
        _env_file=None,
        sportsdataio_api_key="",
        odds_api_key="",
        control_token=TOKEN,
        paper_execution_latency_ms=kwargs.pop("paper_execution_latency_ms", 0),
        **kwargs,
    )


@pytest.fixture
def book(market):
    m = market.model_copy(deep=True)
    m.rules += "\n"
    m.rules_verified, m.market_type, m.notional_value = True, "binary", D(1)
    m.game_id, m.outcome_team = "SYNTHETIC-GAME", "PHI"
    m.correlation_groups = ["game:SYNTHETIC-GAME", "team:NFL:PHI:TEST"]
    return m


@pytest.fixture
def prediction():
    return Forecast(
        raw_probability=D(".98"),
        calibrated_probability=D(".97"),
        conservative_probability=D(".96"),
        no_calibrated_probability=D(".02"),
        no_conservative_probability=D(".01"),
        uncertainty=D(".01"),
        data_quality=95,
        validated=True,
        provisional=False,
        basis="independent-sports",
        model_version="SYNTHETIC-TEST-ONLY",
        factors=["Synthetic fixture; not a real model"],
    )


@pytest.fixture
def controller(ledger):
    c = BotController(ledger, settings())
    c.claim()
    yield c
    c.release()


class Books:
    def __init__(self, book):
        self.book, self.calls = book, 0

    async def executable_market(self, ticker):
        self.calls += 1
        await asyncio.sleep(0)
        return self.book

    async def scan(self):
        return [self.book]

    async def close(self):
        pass


def order(book, key="synthetic-paper-order", qty=5, limit=".52", side="yes"):
    return PaperOrderRequest(
        request_id=key, ticker=book.ticker, side=side, quantity=qty, limit_price=D(limit)
    )


def test_boot_off_and_preserve_emergency_halt(ledger, controller):
    assert not controller.status()["enabled"]
    controller.set_enabled(True)
    assert controller.authority()
    ledger.halt()
    with pytest.raises(RiskRejected, match="halt"):
        controller.set_enabled(True)
    controller.release()
    restarted = BotController(ledger, settings())
    restarted.claim()
    assert not restarted.status()["enabled"] and ledger.portfolio()["halted"]
    restarted.release()


def test_restart_off_fences_old_generation(ledger, controller):
    controller.set_enabled(True)
    authority = controller.authority()
    controller.release()
    restarted = BotController(ledger, settings())
    restarted.claim()
    assert restarted.authority() is None
    restarted.set_enabled(True)
    assert restarted.authority() != authority and controller.authority() is None
    restarted.release()


def test_second_backend_cannot_steal_active_lease(ledger, controller):
    with pytest.raises(RiskRejected, match="Another backend"):
        BotController(ledger, settings()).claim()


def test_lease_expiry_revokes_on_and_cancels_pending(ledger, controller):
    controller.set_enabled(True)
    with ledger.transaction() as session:
        session.add(
            PaperAttempt(
                request_id="pending-test",
                payload="{}",
                created_at=ledger.now(),
                status="pending",
                owner=controller.owner,
            )
        )
    now = ledger.now()
    ledger.now = lambda: now + timedelta(seconds=31)
    assert controller.authority() is None
    controller.heartbeat()
    assert not controller.status()["enabled"]
    with ledger.sessions() as session:
        assert session.get(PaperAttempt, "pending-test").status == "cancelled"


async def test_stop_during_inflight_network_cannot_commit(ledger, controller, book, prediction):
    entered, release = asyncio.Event(), asyncio.Event()

    class Waiting(Books):
        async def executable_market(self, ticker):
            entered.set()
            await release.wait()
            return self.book

    controller.set_enabled(True)
    execution = PaperExecution(Waiting(book), ledger, settings())
    task = asyncio.create_task(execution.submit(order(book), book, prediction, controller.authority()))
    await entered.wait()
    controller.set_enabled(False)
    release.set()
    with pytest.raises(RiskRejected, match="cancelled|revoked"):
        await task
    assert not ledger.history() and ledger.portfolio()["cash"] == 1000


async def test_database_failure_to_persist_stop_still_blocks_inflight_fill(
    ledger, controller, book, prediction, monkeypatch
):
    entered, release = asyncio.Event(), asyncio.Event()

    class Waiting(Books):
        async def executable_market(self, ticker):
            entered.set()
            await release.wait()
            return self.book

    def unavailable():
        raise RuntimeError("SIMULATED-DB-OUTAGE")

    controller.set_enabled(True)
    execution = PaperExecution(Waiting(book), ledger, settings(), controller=controller)
    task = asyncio.create_task(execution.submit(order(book), book, prediction, controller.authority()))
    await entered.wait()
    with monkeypatch.context() as m:
        m.setattr(ledger, "transaction", unavailable)
        with pytest.raises(RuntimeError, match="SIMULATED-DB"):
            controller.disable("Database unavailable")
    assert controller.authority() is None
    release.set()
    with pytest.raises(RiskRejected, match="revoked"):
        await task
    assert not ledger.history()
    controller.heartbeat()  # Recovery persists OFF, never restores prior authority.
    with ledger.sessions() as session:
        assert not session.get(BotState, 1).enabled


@pytest.mark.parametrize("automatic", [False, True])
async def test_emergency_database_outage_blocks_manual_and_bot_until_explicit_reset(
    ledger, controller, book, prediction, monkeypatch, automatic
):
    entered, release = asyncio.Event(), asyncio.Event()

    class Waiting(Books):
        async def executable_market(self, ticker):
            entered.set()
            await release.wait()
            return self.book

    def unavailable():
        raise RuntimeError("SIMULATED-DB-OUTAGE")

    controller.set_enabled(True)
    execution = PaperExecution(Waiting(book), ledger, settings(), controller=controller)
    task = asyncio.create_task(
        execution.submit(order(book), book, prediction, controller.authority() if automatic else None)
    )
    await entered.wait()
    controller.latch_halt()
    with monkeypatch.context() as m:
        m.setattr(ledger, "transaction", unavailable)
        with pytest.raises(RuntimeError):
            ledger.halt()
    release.set()
    with pytest.raises(RiskRejected, match="Emergency"):
        await task
    assert not ledger.history()
    controller.heartbeat()
    assert ledger.portfolio()["halted"]
    with pytest.raises(RiskRejected, match="reset"):
        controller.set_enabled(True)


@pytest.mark.parametrize("automatic", [False, True])
async def test_emergency_stop_during_latency_blocks_every_order(
    ledger, controller, book, prediction, automatic
):
    controller.set_enabled(True)
    execution = PaperExecution(Books(book), ledger, settings(paper_execution_latency_ms=30))
    task = asyncio.create_task(
        execution.submit(order(book), book, prediction, controller.authority() if automatic else None)
    )
    await asyncio.sleep(0.005)
    ledger.halt()
    with pytest.raises(RiskRejected, match="halt|cancelled"):
        await task
    assert not ledger.history() and ledger.portfolio()["halted"]


async def test_concurrent_bot_orders_prevent_doubling_down(ledger, controller, book, prediction):
    controller.set_enabled(True)
    execution = PaperExecution(Books(book), ledger, settings())
    results = await asyncio.gather(
        *(
            execution.submit(order(book, "concurrent-" + str(i)), book, prediction, controller.authority())
            for i in range(8)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert len(ledger.history()) == 1 and ledger.portfolio()["exposure"] <= D("9.91")


async def test_second_quote_partial_fill_prices_fees_and_context(ledger, book, prediction):
    changed = book.model_copy(deep=True)
    changed.yes_bid, changed.yes_ask = D(".50"), D(".51")
    changed.yes_asks = [Level(price=D(".51"), quantity=3), Level(price=D(".52"), quantity=3)]
    client = Books(changed)
    trade = await PaperExecution(client, ledger, settings()).submit(order(book, qty=8), book, prediction)
    assert client.calls == 1 and trade["quantity"] == 6
    assert trade["cost"] == D("3.21") and trade["fees"] == D(".12")
    assert D(ledger.history()[0]["selection"]["slippage"]) == D(".015")
    with ledger.sessions() as session:
        assert session.get(PaperAttempt, trade["request_id"]).status == "partial"


async def test_price_move_outside_limit_rejects(ledger, book, prediction):
    changed = book.model_copy(deep=True)
    changed.yes_asks = [Level(price=D(".53"), quantity=100)]
    with pytest.raises(RiskRejected, match="No fill"):
        await PaperExecution(Books(changed), ledger, settings()).submit(order(book), book, prediction)
    assert not ledger.history()


async def test_aggregate_fill_roi_rechecked_after_depth_walk(ledger, controller, book, prediction):
    controller.set_enabled(True)
    book.yes_bid, book.yes_ask = D(".88"), D(".90")
    book.yes_asks = [Level(price=D(".90"), quantity=1), Level(price=D(".99"), quantity=10)]
    with pytest.raises(RiskRejected, match="aggregate fill"):
        await PaperExecution(Books(book), ledger, settings()).submit(
            order(book, qty=5, limit=".99"), book, prediction, controller.authority()
        )
    assert not ledger.history() and ledger.portfolio()["cash"] == 1000


async def test_same_observed_book_depth_cannot_be_spent_twice(ledger, book, prediction):
    book.yes_asks[0].quantity = 5
    execution = PaperExecution(Books(book), ledger, settings())
    await execution.submit(order(book), book, prediction)
    with pytest.raises(RiskRejected, match="No fill"):
        await execution.submit(order(book, key="second-book-consumer"), book, prediction)
    assert len(ledger.history()) == 1


@pytest.mark.parametrize(
    "fault",
    [
        "probability",
        "roi",
        "stale_forecast",
        "stale_book",
        "depth",
        "rules",
        "data_quality",
        "correlation",
        "fees",
    ],
)
async def test_bot_commit_rechecks_every_gate(ledger, controller, book, prediction, fault):
    controller.set_enabled(True)
    if fault == "probability":
        prediction.conservative_probability = D(".94")
    elif fault == "roi":
        book.yes_bid, book.yes_ask = D(".93"), D(".94")
        book.yes_asks = [Level(price=D(".94"), quantity=100)]
    elif fault == "stale_forecast":
        prediction.timestamp -= timedelta(seconds=301)
    elif fault == "stale_book":
        book.observed_at -= timedelta(seconds=61)
    elif fault == "depth":
        book.yes_asks = []
    elif fault == "rules":
        book.rules_verified = False
    elif fault == "data_quality":
        prediction.data_quality = 89
    elif fault == "correlation":
        book.correlation_groups = []
    else:
        book.fee_verified = False
    with pytest.raises(RiskRejected):
        await PaperExecution(Books(book), ledger, settings()).submit(
            order(book, limit=".99"), book, prediction, controller.authority()
        )
    assert not ledger.history()


async def test_duplicate_order_returns_one_trade_and_rejects_changed_payload(ledger, book, prediction):
    execution = PaperExecution(Books(book), ledger, settings())
    first = await execution.submit(order(book), book, prediction)
    second = await execution.submit(order(book), book, prediction)
    assert first["request_id"] == second["request_id"] and len(ledger.history()) == 1
    with pytest.raises(RiskRejected, match="different order"):
        await execution.submit(order(book, qty=4), book, prediction)


def point(session, timestamp, equity):
    session.add(
        PerformancePoint(
            timestamp=timestamp,
            equity=equity,
            cash=equity,
            realized=0,
            unrealized=0,
            marks_complete=True,
            source="synthetic-test",
        )
    )


def test_empty_performance_and_missing_periods_are_unavailable(ledger):
    r = PerformanceService(ledger).report()
    assert r["realized_roi"] is None and r["win_rate"] is None
    assert r["periods"]["weekly"]["profit"] is None and r["periods"]["monthly"]["profit"] is None
    assert r["total_profit"] == 0 and r["chart"] == [] and r["profitability_supported"] is False


@pytest.mark.parametrize(
    "values,expected", [([1000, 1100, 900, 1000], D(200) / 1100), ([900, 1000], D(".1"))]
)
def test_drawdown_exact_ratio_and_initial_baseline(ledger, values, expected):
    with ledger.transaction() as session:
        for i, value in enumerate(values):
            point(session, ledger.now() - timedelta(seconds=30 - i), value)
    r = PerformanceService(ledger).report()
    assert r["maximum_drawdown"] == expected
    assert min(p["equity"] for p in r["chart"]) == min(values)
    assert max(p["equity"] for p in r["chart"]) == max(values)


def test_week_month_require_observed_boundary_not_just_old_data(ledger):
    ledger.now = lambda: datetime(2026, 10, 27, 12, tzinfo=UTC)
    today = ledger.now().replace(hour=0, minute=0, second=0, microsecond=0)
    week, month = today - timedelta(days=today.weekday()), today.replace(day=1)
    with ledger.transaction() as session:
        point(session, min(week, month) - timedelta(days=1), 900)
    assert PerformanceService(ledger).report()["periods"]["weekly"]["profit"] is None
    with ledger.transaction() as session:
        point(session, week, 950)
        point(session, month, 900)
    r = PerformanceService(ledger).report()
    assert r["periods"]["weekly"]["profit"] == 50 and r["periods"]["monthly"]["profit"] == 100


async def test_performance_uses_actual_cost_basis_after_fees(ledger, book, prediction):
    t = await PaperExecution(Books(book), ledger, settings()).submit(order(book), book, prediction)
    ledger.settle(t["request_id"], "yes")
    r = PerformanceService(ledger).report()
    assert r["total_profit"] == 5 - t["cost"] and r["realized_roi"] == (5 - t["cost"]) / t["cost"]
    assert r["total_fees"] == t["fees"] and r["win_rate"] == 1 and r["settled_positions"] == 1
    assert r["average_expected_roi"] is None  # Manual experiments do not imply qualified model performance.


async def test_fee_cache_coalesces_and_expired_changed_document_fails_closed():
    now, calls = utcnow(), 0
    content = b"SYNTHETIC-FEE-DOCUMENT"

    async def handle(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=content)

    verifier = FeeVerifier(httpx.MockTransport(handle), hashlib.sha256(content).hexdigest(), lambda: now)
    try:
        checked = await asyncio.gather(*(verifier.verify() for _ in range(8)))
        assert len(set(checked)) == 1 and calls == 1
        now += timedelta(hours=2)
        content = b"CHANGED-SYNTHETIC-DOCUMENT"
        with pytest.raises(DataUnavailable, match="changed"):
            await verifier.verify()
        assert calls == 2 and verifier.checked_at != now
    finally:
        await verifier.close()


@pytest.mark.parametrize("status", [302, 403, 500])
async def test_fee_http_failures_do_not_grant_verification(status):
    verifier = FeeVerifier(httpx.MockTransport(lambda r: httpx.Response(status)))
    try:
        with pytest.raises(DataUnavailable):
            await verifier.verify()
        assert verifier.checked_at is None
    finally:
        await verifier.close()


async def test_worker_collection_recovers_but_never_clears_risk_halt(ledger, controller, caplog):
    suite = WorkerSuite(controller, None, None, None, None, settings())
    suite.running, suite.wakes["analysis"] = True, asyncio.Event()
    calls = 0

    async def operation():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("PRIVATE-EXCEPTION-CONTENT")
        suite.running = False

    task = asyncio.create_task(suite.loop("analysis", operation, 0.01, 1))
    await asyncio.sleep(0.02)
    suite.wakes["analysis"].set()
    await asyncio.wait_for(task, 1)
    assert calls == 2 and ledger.portfolio()["halted"]
    assert "PRIVATE-EXCEPTION-CONTENT" not in caplog.text


async def test_background_worker_fills_only_qualified_fixture_then_stop_keeps_holdings(
    ledger, controller, book, prediction, tmp_path
):
    forecasts = SimpleNamespace(
        forecast=lambda m: prediction,
        enrich=lambda m: None,
        match=lambda m: None,
        evidence=EvidenceArchive(tmp_path),
    )
    client = Books(book)
    scanner = Scanner(client, ledger.sessions, ledger, 60, forecaster=forecasts)
    scanner.managed, scanner.controller = True, controller
    scanner.execution = PaperExecution(client, ledger, settings(), forecasts, scanner.refresh_marks)
    suite = WorkerSuite(controller, scanner, None, None, forecasts, settings(), provider_refresh=False)
    suite.start()
    try:
        controller.set_enabled(True)
        for _ in range(100):
            if ledger.history():
                break
            await asyncio.sleep(0.01)
        assert len(ledger.history()) == 1
        assert ledger.history()[0]["selection"]["kind"] == "automatic"
        controller.set_enabled(False)
        await scanner.refresh()
        assert len(ledger.history()) == 1 and ledger.history()[0]["status"] == "open"
    finally:
        await suite.stop()
    assert not controller.status()["enabled"]


async def test_small_recording_budget_visits_both_leagues(ledger, book):
    books = {}
    for i in range(10):
        m = book.model_copy(update={"ticker": f"KXNFLGAME-FAIR-{i}"})
        books[m.ticker] = m
    nba = book.model_copy(update={"ticker": "KXNBAGAME-FAIR-NBA", "league": "NBA"})
    books[nba.ticker] = nba

    class Multiple(Books):
        async def scan(self):
            return list(books.values())

        async def executable_market(self, ticker):
            return books[ticker]

    scanner = Scanner(Multiple(book), ledger.sessions, ledger, 60)
    scanner.managed, scanner.book_budget = True, 2
    await scanner.refresh()
    with ledger.sessions() as session:
        from app.database import MarketObservation

        assert {json.loads(r.payload)["league"] for r in session.scalars(select(MarketObservation))} == {
            "NFL",
            "NBA",
        }


def test_api_auth_controls_refresh_restart_and_live_block(tmp_path, book):
    cfg = settings(
        database_url="sqlite:///" + str(tmp_path / "api.db"), research_directory=str(tmp_path / "research")
    )
    auth = {"Authorization": "Bearer " + TOKEN}
    with TestClient(create_app(cfg, Books(book))) as client:
        assert not client.get("/api/bot").json()["enabled"]
        assert client.post("/api/bot", json={"enabled": True}).status_code == 401
        assert client.post("/api/bot", json={"enabled": True}, headers=auth).status_code == 200
        assert client.get("/api/bot").json()["enabled"]
        assert (
            client.post(
                "/api/bot", json={"enabled": False, "scan_interval_seconds": 1}, headers=auth
            ).status_code
            == 422
        )
        assert not client.post(
            "/api/bot", json={"enabled": False, "scan_interval_seconds": 30}, headers=auth
        ).json()["enabled"]
        assert client.post("/api/emergency-stop", headers=auth).json()["halted"]
        assert client.post("/api/bot", json={"enabled": True}, headers=auth).status_code == 409
        assert client.post("/api/live/enable", headers=auth).status_code == 403
        assert client.get("/api/performance?window=bad").status_code == 422
    with TestClient(create_app(cfg, Books(book))) as client:
        assert not client.get("/api/bot").json()["enabled"]
        assert client.get("/api/portfolio").json()["halted"]


@pytest.mark.parametrize(
    "home_score,away_score,value,outcome,conflict",
    [
        (24, 10, "1", 1, False),
        (10, 24, "1", None, True),
        (20, 20, "0.5", 0, False),
        (20, 20, "0.25", None, False),
    ],
)
async def test_settlement_verifies_scores_preserves_forecast_and_rejects_conflict(
    ledger, book, prediction, tmp_path, home_score, away_score, value, outcome, conflict
):
    trade = await PaperExecution(Books(book), ledger, settings()).submit(order(book), book, prediction)
    original = ledger.history()[0]["forecast"]
    ledger.settle_value(trade["request_id"], D(value), settlement_evidence={"fixture": "SYNTHETIC-ONLY"})
    service = SettlementService(
        Books(book), ledger, SimpleNamespace(evidence=EvidenceArchive(tmp_path)), SportsStore(ledger.sessions)
    )
    with ledger.sessions() as session:
        assert json.loads(session.get(ForecastOutcome, trade["request_id"]).payload)["outcome"] is None
    start = prediction.timestamp + timedelta(seconds=1)
    game = Game(
        game_id=book.game_id,
        league="NFL",
        season=start.year,
        game_date=start.date(),
        starts_at=start,
        home_team="PHI",
        away_team="DAL",
        home_score=home_score,
        away_score=away_score,
        status="final",
        result_available_at=start + timedelta(seconds=1),
        observed_at=start + timedelta(seconds=2),
        source="SYNTHETIC-TEST-RESULT",
    )
    service.store.save("game", [game], "synthetic-fixture")
    ledger.now = lambda: start + timedelta(seconds=3)
    if conflict:
        with pytest.raises(DataUnavailable, match="conflict"):
            service.update_verified_scores()
        assert ledger.portfolio()["halted"]
    else:
        service.update_verified_scores()
    with ledger.sessions() as session:
        assert json.loads(session.get(ForecastOutcome, trade["request_id"]).payload)["outcome"] == outcome
        assert session.get(Trade, trade["request_id"]).status == "settled"
    assert ledger.history()[0]["forecast"] == original


@pytest.mark.parametrize("fault", ["rules", "event", "value"])
async def test_exchange_reconciliation_refuses_changed_identity_rules_or_payout(
    ledger, book, prediction, tmp_path, fault
):
    await PaperExecution(Books(book), ledger, settings()).submit(order(book), book, prediction)

    class Final(Books):
        async def get(self, path, params=None):
            return {
                "market": {
                    "ticker": book.ticker,
                    "event_ticker": "WRONG" if fault == "event" else book.event_ticker,
                    "status": "finalized",
                    "market_type": "binary",
                    "notional_value_dollars": "1",
                    "result": "yes",
                    "settlement_value_dollars": "0" if fault == "value" else "1",
                    "settlement_ts": utcnow().isoformat(),
                    "rules_primary": "CHANGED" if fault == "rules" else book.rules.split("\n")[0],
                    "rules_secondary": "",
                }
            }

    service = SettlementService(
        Final(book), ledger, SimpleNamespace(evidence=EvidenceArchive(tmp_path)), SportsStore(ledger.sessions)
    )
    with pytest.raises(DataUnavailable):
        await service.reconcile()
    assert ledger.history()[0]["status"] == "open"
