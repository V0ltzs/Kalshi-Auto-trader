from datetime import timedelta

import httpx
import pytest
from app.domain import utcnow
from app.kalshi import DataUnavailable, KalshiClient, league_for, parse_market

BASE = "https://api.elections.kalshi.com/trade-api/v2"


def row(ticker="KXNFLGAME-TEST-HOME"):
    return {
        "ticker": ticker,
        "event_ticker": "GAME-1",
        "close_time": (utcnow() + timedelta(days=1)).isoformat(),
        "rules_primary": "Home must win",
        "title": "Home wins",
        "status": "active",
        "yes_bid_dollars": ".48",
        "yes_ask_dollars": ".5",
        "no_bid_dollars": ".5",
        "no_ask_dollars": ".52",
        "volume_fp": "20.00",
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
    }


def test_parser_and_leagues():
    assert parse_market(row()).league == "NFL"
    assert parse_market(row("KXNBAGAME-T-X")).league == "NBA"
    assert league_for("KXWNBAGAME-T-X") == "WNBA"
    assert parse_market(row("KXBTC-TEST")) is None
    m = parse_market(row())
    assert str(m.yes_ask) == "0.5"
    r = row()
    r.pop("rules_primary")
    with pytest.raises(DataUnavailable):
        parse_market(r)


async def test_scan_pagination_and_read_only():
    paths = []

    def handler(req):
        assert req.method == "GET"
        paths.append(str(req.url))
        if req.url.path.endswith("/series"):
            return httpx.Response(200, json={"series": [{"ticker": "KXNFLGAME"}, {"ticker": "KXBTC"}]})
        if not req.url.params.get("cursor"):
            return httpx.Response(200, json={"markets": [row()], "cursor": "page-two"})
        return httpx.Response(200, json={"markets": [row("KXNFLGAME-T-AWAY")], "cursor": ""})

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        markets = await client.scan()
        assert len(markets) == 2
        assert len(paths) == 3
    finally:
        await client.close()


async def test_orderbook_complement_and_event_fee_override():
    def handler(req):
        if req.url.path.endswith("/orderbook"):
            return httpx.Response(
                200,
                json={"orderbook_fp": {"yes_dollars": [[".48", "12.00"]], "no_dollars": [[".5", "7.00"]]}},
            )
        if "/events/" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "event": {
                        "event_ticker": "GAME-1",
                        "series_ticker": "KXNFLGAME",
                        "fee_type_override": "quadratic",
                        "fee_multiplier_override": 2,
                    }
                },
            )
        if "/series/" in req.url.path:
            return httpx.Response(
                200, json={"series": {"ticker": "KXNFLGAME", "fee_type": "quadratic", "fee_multiplier": 1}}
            )
        return httpx.Response(200, json={"market": row()})

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        m = await client.executable_market("KXNFLGAME-TEST-HOME")
        assert str(m.yes_asks[0].price) == "0.5" and m.yes_asks[0].quantity == 7
        assert str(m.no_asks[0].price) == "0.52" and m.no_asks[0].quantity == 12
        assert m.fee_verified and m.fee_multiplier == 2
    finally:
        await client.close()


@pytest.mark.parametrize("fault", ["market", "event", "series"])
async def test_execution_rejects_mismatched_market_and_fee_identities(fault):
    def handler(req):
        if "/events/" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "event": {
                        "event_ticker": "wrong" if fault == "event" else "GAME-1",
                        "series_ticker": "KXNFLGAME",
                    }
                },
            )
        if "/series/" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "series": {
                        "ticker": "wrong" if fault == "series" else "KXNFLGAME",
                        "fee_type": "quadratic",
                        "fee_multiplier": 1,
                    }
                },
            )
        return httpx.Response(
            200, json={"market": row("KXNFLGAME-WRONG" if fault == "market" else "KXNFLGAME-TEST-HOME")}
        )

    client = KalshiClient(BASE, httpx.MockTransport(handler), requests_per_second=5)
    try:
        with pytest.raises(DataUnavailable, match="identity mismatch"):
            await client.executable_market("KXNFLGAME-TEST-HOME")
    finally:
        await client.close()


async def test_repeated_cursor_and_api_denial():
    def handler(req):
        if req.url.path.endswith("/series"):
            return httpx.Response(200, json={"series": [{"ticker": "KXNFLGAME"}]})
        return httpx.Response(200, json={"markets": [], "cursor": "same"})

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        with pytest.raises(DataUnavailable, match="Repeated"):
            await client.scan()
    finally:
        await client.close()
    denied = KalshiClient(BASE, httpx.MockTransport(lambda _: httpx.Response(403)))
    try:
        with pytest.raises(DataUnavailable, match="403"):
            await denied.scan()
    finally:
        await denied.close()


async def test_rate_limit_recovers_with_backoff():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return (
            httpx.Response(429, headers={"Retry-After": "0"})
            if calls == 1
            else httpx.Response(200, json={"series": []})
        )

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        assert await client.get("series") == {"series": []}
        assert calls == 2
    finally:
        await client.close()


async def test_long_rate_limit_fails_closed_and_selected_series_filters():
    client = KalshiClient(
        BASE, httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "120"}))
    )
    try:
        with pytest.raises(DataUnavailable, match="cooldown"):
            await client.get("series")
    finally:
        await client.close()

    def handler(request):
        if request.url.path.endswith("/series"):
            return httpx.Response(200, json={"series": [{"ticker": "KXNFLGAME"}, {"ticker": "KXNBAGAME"}]})
        assert request.url.params["series_ticker"] == "KXNFLGAME"
        return httpx.Response(200, json={"markets": [row()]})

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        assert len(await client.scan(["KXNFLGAME"])) == 1
    finally:
        await client.close()


async def test_failed_scan_cancels_other_series_requests():
    import asyncio

    waiting = asyncio.Event()
    canceled = asyncio.Event()

    async def handler(request):
        if request.url.path.endswith("/series"):
            return httpx.Response(200, json={"series": [{"ticker": "KXNFLGAME"}, {"ticker": "KXNBAGAME"}]})
        if request.url.params["series_ticker"] == "KXNFLGAME":
            await waiting.wait()
            return httpx.Response(403)
        waiting.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            canceled.set()
            raise

    client = KalshiClient(BASE, httpx.MockTransport(handler), requests_per_second=5)
    try:
        with pytest.raises(DataUnavailable, match="403"):
            await client.scan()
        assert canceled.is_set()
    finally:
        await client.close()
