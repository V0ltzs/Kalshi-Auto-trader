"""Read-only public Kalshi REST adapter. There is deliberately no POST order method."""

import asyncio
from datetime import datetime
from decimal import Decimal

import httpx

from .domain import Level, Market


class DataUnavailable(RuntimeError):
    pass


def league_for(ticker: str) -> str | None:
    # Only explicit Kalshi series identifiers; no keyword guesses in descriptions.
    key = ticker.upper().split("-")[0]
    for league, prefix in [
        ("WNBA", "KXWNBA"),
        ("NBA", "KXNBA"),
        ("NFL", "KXNFL"),
        ("NCAA", "KXNCAAMB"),
        ("NCAA", "KXNCAAWB"),
    ]:
        if key.startswith(prefix):
            return league
    return None


def money(row: dict, name: str) -> Decimal | None:
    value = row.get(name + "_dollars")
    if value is not None:
        return Decimal(str(value))
    value = row.get(name)
    return Decimal(str(value)) / 100 if value is not None else None


def parse_market(row: dict) -> Market | None:
    league = league_for(row.get("ticker", ""))
    if not league:
        return None
    rules = row.get("rules_primary", "")
    if not rules or not row.get("event_ticker") or not row.get("close_time"):
        raise DataUnavailable("Sports market lacks rules, event identifier, or close time")
    if row.get("market_type") not in {None, "binary"}:
        raise DataUnavailable("Scalar markets are unsupported")
    notional = money(row, "notional_value")
    if notional is not None and notional != 1:
        raise DataUnavailable("Only one-dollar contracts are supported")
    return Market(
        ticker=row["ticker"],
        event_ticker=row["event_ticker"],
        league=league,
        title=row.get("title", row["ticker"]),
        rules=rules + "\n" + row.get("rules_secondary", ""),
        status=row.get("status", "unknown"),
        close_time=datetime.fromisoformat(row["close_time"].replace("Z", "+00:00")),
        yes_bid=money(row, "yes_bid"),
        yes_ask=money(row, "yes_ask"),
        no_bid=money(row, "no_bid"),
        no_ask=money(row, "no_ask"),
        volume=Decimal(str(row.get("volume_fp", row.get("volume", 0)))),
        market_type=row.get("market_type"),
        notional_value=notional,
        yes_sub_title=row.get("yes_sub_title"),
    )


class KalshiClient:
    def __init__(self, base_url: str, transport=None, requests_per_second: float = 2, fee_verifier=None):
        self.fee_verifier = fee_verifier
        if base_url != "https://api.elections.kalshi.com/trade-api/v2":
            raise ValueError("Only the official read-only production data endpoint is supported")
        self.client = httpx.AsyncClient(
            base_url=base_url + "/",
            timeout=20,
            transport=transport,
            limits=httpx.Limits(max_connections=4),
            follow_redirects=False,
        )
        if not 0 < requests_per_second <= 5:
            raise ValueError("Public request rate must be in (0, 5]")
        self.minimum_interval = 1 / requests_per_second
        self.lock = asyncio.Lock()
        self.last_request = 0.0
        self.cooldown_until = 0.0

    async def close(self):
        await self.client.aclose()
        if self.fee_verifier:
            await self.fee_verifier.close()

    async def get(self, path: str, params: dict | None = None) -> dict:
        for attempt in range(5):
            async with self.lock:
                loop = asyncio.get_running_loop()
                await asyncio.sleep(
                    max(
                        0,
                        self.minimum_interval - (loop.time() - self.last_request),
                        self.cooldown_until - loop.time(),
                    )
                )
                self.last_request = loop.time()
            try:
                response = await self.client.get(path, params=params)
            except httpx.TransportError:
                if attempt == 4:
                    raise DataUnavailable("Kalshi network request failed") from None
                await asyncio.sleep(2**attempt)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 4:
                    retry_after = response.headers.get("Retry-After", "")
                    try:
                        delay = max(2 ** (attempt + 1), float(retry_after))
                    except ValueError:
                        from email.utils import parsedate_to_datetime

                        from .domain import utcnow

                        try:
                            delay = max(
                                2 ** (attempt + 1),
                                (parsedate_to_datetime(retry_after) - utcnow()).total_seconds(),
                            )
                        except (ValueError, TypeError, OverflowError):
                            delay = 2 ** (attempt + 1)
                    if delay > 60:
                        raise DataUnavailable("Kalshi requested a long cooldown; retry later")
                    # All concurrent readers share the cooldown, preventing a retry burst.
                    async with self.lock:
                        self.cooldown_until = max(
                            self.cooldown_until, asyncio.get_running_loop().time() + delay
                        )
                    continue
            if response.is_error:
                raise DataUnavailable(f"Kalshi public API returned HTTP {response.status_code}")
            try:
                result = response.json()
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            except ValueError:
                raise DataUnavailable("Invalid Kalshi JSON response") from None
        raise DataUnavailable("Kalshi retry limit reached")

    async def scan(self, selected_series: list[str] | None = None) -> list[Market]:
        markets = {}
        # Discover all series explicitly, then paginate each NFL/NBA/basketball series.
        series = await self.get("series", {"category": "Sports"})
        if not isinstance(series.get("series"), list):
            raise DataUnavailable("Missing series list")
        tickers = sorted({s["ticker"] for s in series["series"] if league_for(s.get("ticker", ""))})
        if selected_series:
            tickers = [ticker for ticker in tickers if ticker in selected_series]
            if not tickers:
                raise DataUnavailable("Configured sports series not found")
        semaphore = asyncio.Semaphore(4)

        async def scan_series(ticker):
            async with semaphore:
                return await pages(ticker)

        async def pages(ticker):
            rows = []
            cursor = None
            seen = set()
            for _ in range(100):
                params = {"status": "open", "limit": 1000, "series_ticker": ticker}
                if cursor:
                    params["cursor"] = cursor
                data = await self.get("markets", params)
                if not isinstance(data.get("markets"), list):
                    raise DataUnavailable("Missing markets list")
                for row in data["markets"]:
                    market = parse_market(row)
                    if market:
                        rows.append(market)
                cursor = data.get("cursor")
                if not cursor:
                    break
                if cursor in seen:
                    raise DataUnavailable("Repeated pagination cursor")
                seen.add(cursor)
            else:
                raise DataUnavailable("Pagination safety limit reached; incomplete scan rejected")
            return rows

        tasks = [asyncio.create_task(scan_series(ticker)) for ticker in tickers]
        try:
            batches = await asyncio.gather(*tasks)
        except BaseException:
            # A failed/stopped scan must not leave hundreds of queued API requests running.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        for rows in batches:
            for market in rows:
                markets[market.ticker] = market
        return list(markets.values())

    async def executable_market(self, ticker: str) -> Market:
        from urllib.parse import quote

        path = "markets/" + quote(ticker, safe="")
        row = (await self.get(path)).get("market")
        if not isinstance(row, dict):
            raise DataUnavailable("Missing market detail")
        market = parse_market(row)
        if market is None:
            raise DataUnavailable("Unsupported sports market")
        if market.ticker != ticker:
            raise DataUnavailable("Requested market identity mismatch")
        if row.get("fee_waiver_expiration_time"):
            raise DataUnavailable("Fee-waiver handling is unsupported; paper fill rejected")
        if market.market_type != "binary" or market.notional_value != 1:
            raise DataUnavailable("Executable quotes require verified one-dollar binary metadata")
        event = (await self.get("events/" + quote(market.event_ticker, safe=""))).get("event", {})
        series_ticker = event.get("series_ticker")
        if event.get("event_ticker") != market.event_ticker or series_ticker != market.ticker.split("-")[0]:
            raise DataUnavailable("Event or series fee identity mismatch")
        series = (await self.get("series/" + quote(series_ticker, safe=""))).get("series", {})
        if series.get("ticker") != series_ticker:
            raise DataUnavailable("Series fee metadata identity mismatch")
        fee_type = event.get("fee_type_override") or series.get("fee_type")
        multiplier = event.get("fee_multiplier_override")
        if multiplier is None:
            multiplier = series.get("fee_multiplier")
        if (
            fee_type not in {"quadratic", "quadratic_with_maker_fees", "quadratic_with_combo_maker_fees"}
            or multiplier is None
        ):
            raise DataUnavailable("Unsupported or unavailable fee schedule; paper fill rejected")
        market.fee_multiplier = Decimal(str(multiplier))
        if market.fee_multiplier <= 0:
            raise DataUnavailable("Invalid fee multiplier")
        market.fee_verified = True
        market.fee_type = fee_type
        if self.fee_verifier:
            market.fee_document_verified_at = await self.fee_verifier.verify()
            market.fee_document_sha256 = self.fee_verifier.expected_sha256
        market.quote_source = "kalshi-public-rest"
        book = await self.get(path + "/orderbook", {"depth": 100})
        # Kalshi returns YES/NO bids; the opposite bid creates an executable ask.
        fp = book.get("orderbook_fp")
        legacy = book.get("orderbook")
        if fp is not None:
            yes, no = fp.get("yes_dollars", []), fp.get("no_dollars", [])
            scale = Decimal(1)
        elif legacy is not None:
            yes, no = legacy.get("yes", []), legacy.get("no", [])
            scale = Decimal(100)
        else:
            raise DataUnavailable("Missing order book")

        def asks(bids):
            levels = []
            for p, q in bids or []:
                quantity = Decimal(str(q))
                price = 1 - Decimal(str(p)) / scale
                # Orders are whole contracts; discard fractional remainder rather than overfill.
                quantity = quantity.to_integral_value(rounding="ROUND_FLOOR")
                if quantity > 0 and 0 < price < 1:
                    levels.append(Level(price=price, quantity=int(quantity)))
            return sorted(levels, key=lambda level: level.price)

        from .domain import utcnow

        market.observed_at = utcnow()
        market.yes_asks, market.no_asks = asks(no), asks(yes)
        market.yes_ask = market.yes_asks[0].price if market.yes_asks else None
        market.no_ask = market.no_asks[0].price if market.no_asks else None
        # Summary bid prices may predate the book; use the same book for both sides.
        market.yes_bid = 1 - market.no_ask if market.no_ask is not None else None
        market.no_bid = 1 - market.yes_ask if market.yes_ask is not None else None
        if market.yes_bid is not None and market.no_bid is not None and market.yes_bid + market.no_bid > 1:
            raise DataUnavailable("Crossed binary order book rejected")
        return market


def settlement_value(row, ticker, now=None):
    """Use the exchange's finalized dollar payout, never infer it from game scores."""
    if row.get("ticker") != ticker or row.get("status") not in {"finalized", "settled"}:
        raise DataUnavailable("Matching finalized market required for settlement")
    if row.get("market_type") != "binary" or money(row, "notional_value") != 1:
        raise DataUnavailable("Verified one-dollar binary settlement required")
    value = money(row, "settlement_value")
    result = row.get("result")
    if value is None or not value.is_finite() or not 0 <= value <= 1:
        raise DataUnavailable("Verified settlement dollar value is missing or invalid")
    if result == "yes" and value != 1 or result == "no" and value != 0:
        raise DataUnavailable("Settlement result and dollar value disagree")
    if result not in {"yes", "no", "scalar"} or not row.get("settlement_ts"):
        raise DataUnavailable("Incomplete settlement evidence")
    try:
        settled = datetime.fromisoformat(row["settlement_ts"].replace("Z", "+00:00"))
    except ValueError:
        raise DataUnavailable("Invalid settlement timestamp") from None
    if settled.tzinfo is None:
        raise DataUnavailable("Timezone-aware settlement timestamp required")
    from .domain import utcnow

    if settled > (now or utcnow()):
        raise DataUnavailable("Future settlement evidence rejected")
    return value
