"""Synthetic fault/risk scenarios; PostgreSQL variants connect to an actual local server."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D

import httpx
import pytest
from app.config import Settings
from app.domain import PaperOrderRequest
from app.kalshi import DataUnavailable
from app.operations import BotController
from app.paper import PaperEngine, RiskRejected
from app.sports.providers import TheOddsAPI
from app.sports.service import SportsService
from test_phase4 import book as _book
from test_phase4 import prediction as _prediction
from test_phase4 import settings


@pytest.fixture
def book(market):
    return _book.__wrapped__(market)


@pytest.fixture
def prediction():
    return _prediction.__wrapped__()


def test_concurrent_fills_and_settlements_remain_idempotent(durable_db, book, prediction):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, D(1000))
    order = PaperOrderRequest(
        request_id="SYNTHETIC-CONCURRENT-PHASE7",
        ticker=book.ticker,
        side="yes",
        quantity=1,
        limit_price=D(".50"),
    )
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: paper.fill(order, book, prediction), range(4)))
    assert len(paper.history()) == 1 and len({r["request_id"] for r in results}) == 1
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: paper.settle(order.request_id, "yes"), range(4)))
    assert paper.portfolio()["cash"] == 1000 + D(1) - D(paper.history()[0]["cost"])
    with pytest.raises(RiskRejected, match="Conflicting settlement"):
        paper.settle(order.request_id, "no")


def test_restart_reconnect_boots_off_preserves_halt_and_lease_exclusion(durable_db):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, D(1000))
    first = BotController(paper, settings())
    first.claim()
    first.set_enabled(True)
    with pytest.raises(RiskRejected, match="Another backend"):
        BotController(paper, settings()).claim()
    first.release()
    paper.halt()
    engine.dispose()  # Force real connection replacement on PostgreSQL.
    restarted = PaperEngine(engine, sessions, D(9999))
    second = BotController(restarted, settings())
    second.claim()
    try:
        status = second.status()
        assert not status["enabled"] and status["account_halted"]
        assert restarted.portfolio()["cash"] == 1000
        with pytest.raises(RiskRejected, match="halt"):
            second.set_enabled(True)
    finally:
        second.release()


async def test_provider_quota_headers_and_restart_backoff_are_durable(durable_db):
    _, sessions = durable_db

    def response(request):
        return httpx.Response(
            401,
            json={"error_code": "OUT_OF_USAGE_CREDITS", "secret_echo": "SYNTHETIC-SECRET"},
            headers={
                "x-requests-remaining": "0",
                "x-requests-used": "500",
                "x-requests-last": "1",
                "retry-after": "600",
            },
        )

    provider = TheOddsAPI("SYNTHETIC-CREDENTIAL-ONLY", httpx.MockTransport(response))
    try:
        with pytest.raises(DataUnavailable, match="quota_exhausted") as error:
            await provider.fetch("NFL")
        assert "SYNTHETIC" not in str(error.value)
        assert provider.last_health["quota"] == {"remaining": 0, "used": 500, "last_request_credits": 1}
        service = SportsService(Settings(_env_file=None), sessions)
        service.provider_failure("the-odds-api-NFL", str(error.value), provider)
        assert not service.provider_due("the-odds-api-NFL")
        restarted = SportsService(Settings(_env_file=None), sessions)
        assert not restarted.provider_due("the-odds-api-NFL")
        assert restarted.store.status()["feeds"][0]["quota"]["remaining"] == 0
    finally:
        await provider.close()


async def test_retry_after_honors_long_delays_and_http_dates(durable_db):
    from datetime import timedelta
    from email.utils import format_datetime

    from app.domain import utcnow

    _, sessions = durable_db
    target = utcnow() + timedelta(days=3)
    for header in [str(3 * 86400), format_datetime(target)]:
        provider = TheOddsAPI(
            "SYNTHETIC-ONLY",
            httpx.MockTransport(
                lambda request, header=header: httpx.Response(429, json={}, headers={"retry-after": header})
            ),
        )
        try:
            with pytest.raises(DataUnavailable, match="rate_limited") as error:
                await provider.fetch("NBA")
            assert provider.last_health["retry_after_seconds"] >= 3 * 86400 - 1
            service = SportsService(Settings(_env_file=None), sessions)
            service.provider_failure("the-odds-api-NBA", str(error.value), provider)
            assert not service.provider_due("the-odds-api-NBA")
        finally:
            await provider.close()
