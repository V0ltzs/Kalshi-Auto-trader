"""Official public history collection with explicit price-versus-depth coverage."""

from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import quote

from ..domain import utcnow
from ..kalshi import DataUnavailable, settlement_value
from .fees import FEE_DOCUMENT, fee_at


def candle_quotes(rows):
    quotes = []
    for row in rows:

        def close(side, row=row):
            data = row.get(side, {})
            # Archived schema uses dollar strings named `close`; live uses
            # `close_dollars`. Neither is a legacy integer-cent quote.
            value = data.get("close_dollars", data.get("close"))
            if value is None:
                return None
            price = Decimal(str(value))
            if not price.is_finite() or not 0 <= price <= 1:
                raise DataUnavailable("Invalid historical quote price")
            return price

        bid, ask = close("yes_bid"), close("yes_ask")
        quotes.append(
            {
                "end_period_ts": row["end_period_ts"],
                "yes_bid": bid,
                "yes_ask": ask,
                "no_bid": 1 - ask if ask is not None else None,
                "no_ask": 1 - bid if bid is not None else None,
                "consistent": bid is not None and ask is not None and bid <= ask,
                "displayed_depth": None,
            }
        )
    return quotes


async def market_detail(client, ticker):
    path = "markets/" + quote(ticker, safe="")
    try:
        return (await client.get(path))["market"]
    except DataUnavailable as e:
        if "HTTP 404" not in str(e):
            raise
        return (await client.get("historical/" + path))["market"]


async def collect_history(client, archive, ticker, hours=24):
    if not 1 <= hours <= 48:
        raise ValueError("History collection window must be 1–48 hours")
    row = await market_detail(client, ticker)
    if row.get("ticker") != ticker:
        raise DataUnavailable("Historical ticker mismatch")
    cutoff = await client.get("historical/cutoff")
    cutoff_ts = datetime.fromisoformat(cutoff["market_settled_ts"].replace("Z", "+00:00"))
    settled_ts = (
        datetime.fromisoformat(row["settlement_ts"].replace("Z", "+00:00"))
        if row.get("settlement_ts")
        else None
    )
    archived = bool(settled_ts and settled_ts < cutoff_ts)
    event = (await client.get("events/" + quote(row["event_ticker"], safe=""))).get("event", {})
    series = event.get("series_ticker")
    if not series:
        raise DataUnavailable("Historical event lacks series identity")
    end = min(utcnow(), datetime.fromisoformat(row["close_time"].replace("Z", "+00:00")))
    start = end - timedelta(hours=hours)
    path = (
        ("historical/markets/" + quote(ticker, safe="") + "/candlesticks")
        if archived
        else ("series/" + quote(series, safe="") + "/markets/" + quote(ticker, safe="") + "/candlesticks")
    )
    candles = await client.get(
        path, {"start_ts": int(start.timestamp()), "end_ts": int(end.timestamp()), "period_interval": 1}
    )
    if not isinstance(candles.get("candlesticks"), list):
        raise DataUnavailable("Historical candles missing")
    series_fees = await client.get("series/fee_changes", {"series_ticker": series, "show_historical": "true"})
    event_fees, cursor, seen = [], None, set()
    for _ in range(100):
        params = {"event_ticker": row["event_ticker"], "limit": 100}
        if cursor:
            params["cursor"] = cursor
        response = await client.get("events/fee_changes", params)
        if not isinstance(response.get("event_fee_changes"), list):
            raise DataUnavailable("Historical event fees missing")
        event_fees.extend(response["event_fee_changes"])
        cursor = response.get("cursor")
        if not cursor:
            break
        if cursor in seen:
            raise DataUnavailable("Repeated fee-history cursor")
        seen.add(cursor)
    else:
        raise DataUnavailable("Incomplete event fee history rejected")
    value = settlement_value(row, ticker) if row.get("status") in {"finalized", "settled"} else None
    records = {
        "market": archive.save("markets", row, "Kalshi public market detail"),
        "cutoff": archive.save("cutoff", cutoff, "Kalshi historical/cutoff"),
        "candles": archive.save("candles", candles, "Kalshi " + path),
        "series_fees": archive.save("fees", series_fees, "Kalshi series/fee_changes?show_historical=true"),
        "event_fees": archive.save(
            "fees", {"event_fee_changes": event_fees}, "Kalshi events/fee_changes; complete pagination"
        ),
    }
    if value is not None:
        records["settlement"] = archive.save("settlements", row, "Kalshi finalized market settlement")
    rows = candles["candlesticks"]
    quotes = candle_quotes(rows)
    try:
        fee = fee_at(
            start, series, row["event_ticker"], series_fees.get("series_fee_change_arr", []), event_fees, True
        )
        fee_coverage = fee.model_dump(mode="json")
    except DataUnavailable as e:
        fee_coverage = {"schedule_verified": False, "reason": str(e)}
    return {
        "ticker": ticker,
        "archived_endpoint": archived,
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "candles": len(rows),
        "consistent_close_quote_pairs": sum(q["consistent"] for q in quotes),
        "missing_or_crossed_close_quote_pairs": sum(not q["consistent"] for q in quotes),
        "first_close_quotes": {k: str(v) if isinstance(v, Decimal) else v for k, v in quotes[0].items()}
        if quotes
        else None,
        "period_minutes": 1,
        "first_candle_ts": min((r["end_period_ts"] for r in rows), default=None),
        "last_candle_ts": max((r["end_period_ts"] for r in rows), default=None),
        "series_fee_changes": len(series_fees.get("series_fee_change_arr", [])),
        "event_fee_changes": len(event_fees),
        "yes_settlement_value": str(value) if value is not None else None,
        "fee_at_window_start": fee_coverage,
        "fee_document": FEE_DOCUMENT,
        "execution_grade_available": False,
        "net_profit": None,
        "profitability_supported": False,
        "missing_execution_evidence": [
            "Historical displayed order-book depth",
            "Recorded pregame independent forecasts and feature availability",
            "Actual paid fees and exact rounding; replay uses conservative schedule costs",
        ],
        "coverage": "Actual historical YES bid/ask OHLC and exchange settlement; NO quotes are complementary, not separate outcomes",
        "evidence": records,
    }
