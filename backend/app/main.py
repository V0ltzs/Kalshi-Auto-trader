import secrets
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from .config import Settings
from .database import make_database
from .domain import PaperOrderRequest, RiskPolicyRequest
from .finance import eligible, expected_value, position_size
from .kalshi import DataUnavailable, KalshiClient
from .paper import PaperEngine, RiskRejected
from .probability import provisional_consensus
from .scanner import Scanner


def respond(value):
    return JSONResponse(content=jsonable_encoder(value, custom_encoder={Decimal: str}))


def create_app(settings: Settings | None = None, client=None):
    settings = settings or Settings()
    engine, sessions = make_database(settings.database_url)
    paper = PaperEngine(engine, sessions, settings.paper_initial_cash)
    kalshi = client or KalshiClient(
        settings.kalshi_base_url, requests_per_second=settings.kalshi_requests_per_second
    )
    scanner = Scanner(
        kalshi,
        sessions,
        paper,
        settings.scan_interval_seconds,
        settings.scan_series if client is None else None,
    )

    @asynccontextmanager
    async def lifespan(app):
        yield
        await scanner.stop()
        await kalshi.close()
        engine.dispose()

    app = FastAPI(title="Kalshi Quant AI — Paper Research", version="0.1.0", lifespan=lifespan)
    app.state.paper, app.state.scanner = paper, scanner

    def authorize(authorization: str | None = Header(default=None)):
        if len(settings.control_token) < 24:
            raise HTTPException(503, "Set CONTROL_TOKEN to at least 24 characters before using controls")
        supplied = (authorization or "").removeprefix("Bearer ")
        if not secrets.compare_digest(supplied, settings.control_token):
            raise HTTPException(401, "Valid control token required")

    @app.exception_handler(RiskRejected)
    async def risk_error(request, exc):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(DataUnavailable)
    async def data_error(request, exc):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "mode": "paper", "live_enabled": False, "model": "provisional"}

    @app.get("/api/portfolio")
    def portfolio():
        return respond(paper.portfolio())

    @app.get("/api/trades")
    def trades():
        return respond(paper.history())

    @app.get("/api/scanner")
    def scanner_status():
        return scanner.status()

    def opportunity(market, side="yes", snap=None):
        forecast = scanner.forecasts.get(market.ticker) or provisional_consensus(
            market.yes_bid, market.yes_ask
        )
        p = (
            forecast.conservative_probability
            if side == "yes"
            else max(
                Decimal(0),
                1
                - (
                    forecast.calibrated_probability
                    if forecast.calibrated_probability is not None
                    else forecast.raw_probability
                )
                - forecast.uncertainty,
            )
        )
        ask = market.yes_ask if side == "yes" else market.no_ask
        levels = market.yes_asks if side == "yes" else market.no_asks
        reasons = eligible(market, forecast, side)
        snap = snap or paper.portfolio()
        policy = snap["risk_policy"]
        if p < policy["probability_threshold"] and "Conservative probability below 95%" not in reasons:
            reasons.append("Below configured probability threshold")
        if snap["halted"]:
            reasons.append("Paper trading halted")
        if snap["remaining"] <= 0:
            reasons.append("No remaining permitted capital")
        ev = (
            expected_value(p, ask, multiplier=market.fee_multiplier)
            if ask is not None and 0 < ask < 1
            else None
        )
        if ev and ev["expected_roi"] < policy["minimum_roi"]:
            reasons.append("Below configured minimum ROI")
        size = (
            position_size(
                ask,
                p,
                [
                    snap["remaining"],
                    snap["equity"] * policy["trade_fraction"],
                    snap["equity"] * policy["event_fraction"]
                    - snap["event_exposures"].get(market.event_ticker, Decimal(0)),
                ],
                sum(level.quantity for level in levels),
                market.fee_multiplier,
            )
            if ev
            else 0
        )
        return {
            "market": market,
            "side": side,
            "forecast": forecast,
            "conservative_probability": p,
            "ev": ev,
            "recommended_quantity": size if not reasons else 0,
            "eligible": not reasons,
            "reasons": reasons,
            "category": "REJECTED" if reasons else "AUTO-TRADE ELIGIBLE",
        }

    @app.get("/api/markets")
    def markets(
        search: str = "",
        category: str = "ALL",
        sort: str = "roi",
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
    ):
        snap = paper.portfolio()
        matching = [
            m
            for m in scanner.markets.values()
            if search.lower() in f"{m.title} {m.league} {m.ticker}".lower()
        ]
        rows = [opportunity(m, snap=snap) for m in matching]

        def keep(row):
            return (
                category == "ALL"
                or category == "HIGH CONFIDENCE"
                and row["conservative_probability"] >= Decimal(".95")
                or category == "BEST VALUE"
                and row["ev"]
                and row["ev"]["expected_roi"] > 0
                or category == "AUTO-TRADE ELIGIBLE"
                and row["eligible"]
                or category == "NEARLY QUALIFIED"
                and len(row["reasons"]) <= 2
                or category == "REJECTED"
                and not row["eligible"]
            )

        rows = [row for row in rows if keep(row)]

        def key(row):
            if sort == "probability":
                return row["conservative_probability"]
            if sort == "liquidity":
                return row["market"].volume
            return row["ev"]["expected_roi"] if row["ev"] else Decimal(-999)

        rows.sort(key=key, reverse=True)
        return respond(
            {"items": rows[offset : offset + limit], "total": len(rows), "offset": offset, "limit": limit}
        )

    @app.get("/api/markets/{ticker}")
    async def detail(ticker: str):
        return respond(opportunity(await kalshi.executable_market(ticker)))

    @app.post("/api/scanner/start", dependencies=[Depends(authorize)])
    async def start():
        scanner.start()
        return scanner.status()

    @app.post("/api/scanner/stop", dependencies=[Depends(authorize)])
    async def stop():
        await scanner.stop()
        return scanner.status()

    @app.post("/api/scanner/refresh", dependencies=[Depends(authorize)])
    async def refresh():
        try:
            await scanner.refresh()
        except Exception:
            raise HTTPException(502, scanner.error) from None
        return scanner.status()

    @app.post("/api/paper/orders", dependencies=[Depends(authorize)])
    async def order(body: PaperOrderRequest):
        try:
            market = await kalshi.executable_market(body.ticker)
        except Exception:
            paper.halt()
            raise HTTPException(502, "Market data verification failed; paper trading halted") from None
        forecast = provisional_consensus(market.yes_bid, market.yes_ask)
        return respond(paper.fill(body, market, forecast))

    @app.post("/api/paper/reconcile", dependencies=[Depends(authorize)])
    async def reconcile():
        results = []
        for trade in paper.history():
            if trade["status"] != "open":
                continue
            from urllib.parse import quote

            response = await kalshi.get("markets/" + quote(trade["ticker"], safe=""))
            market = response.get("market", {})
            if market.get("status") in {"settled", "finalized"} and market.get("result") in {"yes", "no"}:
                results.append(paper.settle(trade["request_id"], market["result"]))
        return respond({"settled": results})

    @app.post("/api/emergency-stop", dependencies=[Depends(authorize)])
    async def emergency_stop():
        await scanner.stop()
        return respond(paper.halt())

    @app.post("/api/paper/resume", dependencies=[Depends(authorize)])
    async def resume():
        if scanner.error or not scanner.last_success:
            raise HTTPException(409, "Successful fresh scan required before resuming")
        from .domain import utcnow

        if (utcnow() - scanner.last_success).total_seconds() > 60:
            raise HTTPException(409, "Scan is stale")
        with paper.transaction() as session:
            from .database import Account, Audit, RiskPolicy

            account = session.get(Account, 1)
            paper.roll_day(account)
            policy = session.get(RiskPolicy, 1)
            if account.day_pnl <= -account.day_equity * policy.drawdown_fraction:
                raise RiskRejected("Daily loss limit remains active")
            account.halted = False
            session.add(Audit(timestamp=utcnow(), action="paper_resume", detail="User authorized resume"))
        return respond(paper.portfolio())

    @app.post("/api/risk", dependencies=[Depends(authorize)])
    def configure_risk(body: RiskPolicyRequest):
        return respond(paper.configure(body))

    @app.post("/api/live/enable", dependencies=[Depends(authorize)])
    def live_disabled():
        raise HTTPException(403, "Live execution is not implemented in Phase 1")

    return app
