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
                        "series_ticker": "KXNFLGAME",
                        "fee_type_override": "quadratic",
                        "fee_multiplier_override": 2,
                    }
                },
            )
        if "/series/" in req.url.path:
            return httpx.Response(200, json={"series": {"fee_type": "quadratic", "fee_multiplier": 1}})
        return httpx.Response(200, json={"market": row()})

    client = KalshiClient(BASE, httpx.MockTransport(handler))
    try:
        m = await client.executable_market("KXNFLGAME-TEST-HOME")
        assert str(m.yes_asks[0].price) == "0.5" and m.yes_asks[0].quantity == 7
        assert str(m.no_asks[0].price) == "0.52" and m.no_asks[0].quantity == 12
        assert m.fee_verified and m.fee_multiplier == 2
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
