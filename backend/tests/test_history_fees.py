from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from app.kalshi import DataUnavailable
from app.research.fees import fee_at
from app.research.history import candle_quotes

TIME = datetime(2026, 10, 1, tzinfo=UTC)


def series(time=TIME - timedelta(days=1), multiplier=1):
    return {
        "series_ticker": "KXNFLGAME",
        "scheduled_ts": time.isoformat(),
        "fee_type": "quadratic",
        "fee_multiplier": multiplier,
    }


def event(time, multiplier):
    return {
        "series_ticker": "KXNFLGAME",
        "event_ticker": "event",
        "scheduled_ts": time.isoformat(),
        "fee_type_override": "quadratic" if multiplier is not None else None,
        "fee_multiplier_override": multiplier,
    }


def test_fee_schedule_uses_time_applicable_changes_and_cleared_event_override():
    s = [series(), series(TIME + timedelta(days=1), 3)]
    ev = [event(TIME - timedelta(hours=1), 2), event(TIME + timedelta(hours=1), None)]
    before = fee_at(TIME, "KXNFLGAME", "event", s, ev, True)
    assert before.multiplier == 2 and before.effective_to == TIME + timedelta(hours=1)
    after = fee_at(TIME + timedelta(hours=2), "KXNFLGAME", "event", s, ev, True)
    assert after.multiplier == 1 and after.effective_to == TIME + timedelta(days=1)


@pytest.mark.parametrize(
    "fault",
    [
        "older_document",
        "future_document",
        "no_past_series",
        "incomplete_event",
        "wrong_series",
        "unsupported_type",
    ],
)
def test_no_invented_historical_fees_or_current_fallback(fault):
    time, rows, complete = TIME, [series()], True
    if fault == "older_document":
        time = datetime(2026, 6, 1, tzinfo=UTC)
    if fault == "future_document":
        time = datetime(2026, 10, 15, tzinfo=UTC)
    if fault == "no_past_series":
        rows = [series(TIME + timedelta(days=1))]
    if fault == "incomplete_event":
        complete = False
    if fault == "wrong_series":
        rows[0]["series_ticker"] = "KXNBAGAME"
    if fault == "unsupported_type":
        rows[0]["fee_type"] = "flat"
    with pytest.raises(DataUnavailable):
        fee_at(time, "KXNFLGAME", "event", rows, [], complete)


def test_archived_and_current_candle_dollar_schema_and_missing_quotes():
    r = candle_quotes(
        [
            {"end_period_ts": 1, "yes_bid": {"close": ".40"}, "yes_ask": {"close": ".42"}},
            {"end_period_ts": 2, "yes_bid": {"close_dollars": ".3"}, "yes_ask": {"close_dollars": ".35"}},
            {"end_period_ts": 3, "price": {"close_dollars": ".99"}, "volume_fp": "10000"},
        ]
    )
    assert r[0]["no_bid"] == D(".58") and r[0]["no_ask"] == D(".60")
    assert r[1]["no_bid"] == D(".65") and r[1]["displayed_depth"] is None
    assert r[2]["yes_ask"] is None and not r[2]["consistent"]


def test_crossed_candle_not_silently_repaired():
    r = candle_quotes([{"end_period_ts": 1, "yes_bid": {"close": ".8"}, "yes_ask": {"close": ".7"}}])
    assert not r[0]["consistent"]


def test_conflicting_simultaneous_fee_changes_rejected():
    with pytest.raises(DataUnavailable, match="Conflicting"):
        fee_at(TIME, "KXNFLGAME", "event", [series(multiplier=1), series(multiplier=2)], [], True)


async def test_collector_routes_archived_candles_and_never_fills_from_volume(tmp_path):
    from app.research.archive import EvidenceArchive
    from app.research.history import collect_history

    paths = []
    row = {
        "ticker": "KXNBAGAME-FIXTURE-BOS",
        "event_ticker": "event",
        "market_type": "binary",
        "notional_value_dollars": "1",
        "status": "finalized",
        "result": "no",
        "settlement_value_dollars": "0",
        "settlement_ts": "2026-06-14T03:30:00Z",
        "close_time": "2026-06-14T03:29:00Z",
    }

    class Client:
        async def get(self, path, params=None):
            paths.append(path)
            if path == "markets/" + row["ticker"]:
                raise DataUnavailable("Kalshi public API returned HTTP 404")
            if path == "historical/markets/" + row["ticker"]:
                return {"market": row}
            if path == "historical/cutoff":
                return {"market_settled_ts": "2026-08-14T00:00:00Z"}
            if path == "events/event":
                return {"event": {"series_ticker": "KXNBAGAME"}}
            if path.endswith("candlesticks"):
                return {
                    "candlesticks": [
                        {
                            "end_period_ts": 1781321520,
                            "yes_bid": {"close": ".40"},
                            "yes_ask": {"close": ".42"},
                            "volume": "1000",
                        }
                    ]
                }
            if path == "series/fee_changes":
                return {"series_fee_change_arr": []}
            if path == "events/fee_changes":
                return {"event_fee_changes": [], "cursor": ""}
            raise AssertionError(path)

    result = await collect_history(Client(), EvidenceArchive(tmp_path), row["ticker"])
    assert "historical/markets/" + row["ticker"] + "/candlesticks" in paths
    assert result["candles"] == 1 and not result["execution_grade_available"]
    assert result["net_profit"] is None and not result["fee_at_window_start"]["schedule_verified"]
