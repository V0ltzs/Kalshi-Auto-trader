import secrets
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from .config import Settings
from .control import TradingController
from .database import make_database
from .domain import PaperOrderRequest, RiskPolicyRequest
from .finance import conservative_for, eligible, expected_value, position_size
from .kalshi import DataUnavailable, KalshiClient, settlement_value
from .ml.service import ForecastService
from .paper import PaperEngine, RiskRejected
from .research.history import market_detail
from .scanner import Scanner
from .sports.service import SportsService


def respond(value):
    return JSONResponse(content=jsonable_encoder(value, custom_encoder={Decimal: str}))


def create_app(settings: Settings | None = None, client=None):
    settings = settings or Settings()
    engine, sessions = make_database(settings.database_url)
    paper = PaperEngine(engine, sessions, settings.paper_initial_cash)
    control = TradingController(paper)
    kalshi = client or KalshiClient(
        settings.kalshi_base_url, requests_per_second=settings.kalshi_requests_per_second
    )
    sports = SportsService(settings, sessions)
    forecasts = ForecastService(settings, sports.store)
    scanner = Scanner(
        kalshi,
        sessions,
        paper,
        settings.scan_interval_seconds,
        settings.scan_series if client is None else None,
        forecaster=forecasts,
        sports=sports,
        control=control,
        book_samples_per_league=settings.book_samples_per_league,
    )

    @asynccontextmanager
    async def lifespan(app):
        scanner.monitor()
        if settings.worker_autostart:
            scanner.start()
        try:
            yield
        finally:
            await scanner.shutdown()
        await kalshi.close()
        engine.dispose()

    app = FastAPI(title="Kalshi Quant AI — Paper Research", version="0.1.0", lifespan=lifespan)
    app.state.paper, app.state.scanner = paper, scanner
    app.state.control = control
    app.state.sports, app.state.forecasts = sports, forecasts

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
        return {
            "status": "ok",
            "mode": "paper",
            "live_enabled": False,
            "model": "independent-sports" if forecasts.models else "unavailable",
            "worker": scanner.status(),
        }

    @app.get("/api/trading")
    def trading_status():
        return respond({**control.status(), "events": control.events()})

    @app.post("/api/trading/start", dependencies=[Depends(authorize)])
    async def trading_start():
        result = control.change(True)
        scanner.start()
        return respond(result)

    @app.post("/api/trading/stop", dependencies=[Depends(authorize)])
    async def trading_stop():
        return respond(control.change(False))

    @app.get("/api/performance")
    def performance(period: str = Query(default="24h", pattern="^(24h|7d|30d|all)$")):
        from .performance import performance_report

        return respond(performance_report(paper, period))

    @app.get("/api/portfolio")
    def portfolio():
        return respond(paper.portfolio())

    @app.get("/api/trades")
    def trades():
        return respond(paper.history())

    @app.get("/api/scanner")
    def scanner_status():
        return scanner.status()

    def opportunity(market, side="yes", snap=None, details=False):
        forecast = scanner.forecasts.get(market.ticker) or forecasts.forecast(market)
        p = conservative_for(forecast, side)
        ask = market.yes_ask if side == "yes" else market.no_ask
        levels = market.yes_asks if side == "yes" else market.no_asks
        reasons = eligible(market, forecast, side)
        snap = snap or paper.portfolio()
        policy = snap["risk_policy"]
        if p < policy["probability_threshold"] and "Conservative probability below 95%" not in reasons:
            reasons.append("Below configured probability threshold")
        if not snap["correlation_complete"]:
            reasons.append("Portfolio correlation metadata is incomplete")
        if not snap["marks_complete"]:
            reasons.append("Portfolio liquidation marks are incomplete")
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
                [paper.permitted_budget(snap, market)],
                sum(level.quantity for level in levels),
                market.fee_multiplier,
            )
            if ev
            else 0
        )
        if size <= 0:
            reasons.append("No permitted quantity under capital, liquidity, or correlated exposure limits")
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
            "liquidity": sum(level.quantity for level in levels),
            "sports": forecasts.game_details(forecasts.match(market))
            if details and market.game_id and forecasts.match(market)
            else None,
        }

    @app.get("/api/markets")
    def markets(
        search: str = "",
        category: str = "ALL",
        sort: str = "roi",
        both_sides: bool = False,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
    ):
        snap = paper.portfolio()
        matching = [
            m
            for m in scanner.markets.values()
            if search.lower() in f"{m.title} {m.league} {m.ticker}".lower()
        ]
        rows = [
            opportunity(m, side=side, snap=snap)
            for m in matching
            for side in (("yes", "no") if both_sides else ("yes",))
        ]

        def keep(row):
            return (
                category == "ALL"
                or category in {"NFL", "NBA"}
                and row["market"].league == category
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
                return row["liquidity"]
            return row["ev"]["expected_roi"] if row["ev"] else Decimal(-999)

        rows.sort(key=key, reverse=True)
        return respond(
            {"items": rows[offset : offset + limit], "total": len(rows), "offset": offset, "limit": limit}
        )

    @app.get("/api/markets/{ticker}")
    async def detail(ticker: str):
        return respond(opportunity(await kalshi.executable_market(ticker), details=True))

    @app.post("/api/scanner/start", dependencies=[Depends(authorize)])
    async def start():
        scanner.start()
        return scanner.status()

    @app.post("/api/scanner/stop", dependencies=[Depends(authorize)])
    async def stop():
        control.change(False)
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
        ticket = control.ticket()
        try:
            market = await kalshi.executable_market(body.ticker)
        except Exception:
            paper.halt()
            raise HTTPException(502, "Market data verification failed; paper trading halted") from None
        await scanner.refresh_marks()
        forecast = forecasts.forecast(market)
        return respond(paper.fill(body, market, forecast, ticket=ticket))

    @app.post("/api/paper/reconcile", dependencies=[Depends(authorize)])
    async def reconcile():
        results = []
        for trade in paper.history():
            if trade["status"] != "open":
                continue
            market = await market_detail(kalshi, trade["ticker"])
            if market.get("status") in {"settled", "finalized"}:
                value = settlement_value(market, trade["ticker"])
                forecasts.evidence.save("settlements", market, "Kalshi finalized market settlement")
                results.append(paper.settle_value(trade["request_id"], value))
        return respond({"settled": results})

    @app.post("/api/emergency-stop", dependencies=[Depends(authorize)])
    async def emergency_stop():
        control.change(False)
        result = paper.halt()
        await scanner.stop()
        return respond(result)

    @app.post("/api/paper/resume", dependencies=[Depends(authorize)])
    async def resume():
        if scanner.error or not scanner.last_success:
            raise HTTPException(409, "Successful fresh scan required before resuming")
        from .domain import utcnow

        if (utcnow() - scanner.last_success).total_seconds() > 60:
            raise HTTPException(409, "Scan is stale")
        await scanner.refresh_marks()
        return respond(paper.resume())

    @app.post("/api/risk", dependencies=[Depends(authorize)])
    def configure_risk(body: RiskPolicyRequest):
        return respond(paper.configure(body))

    @app.get("/api/research")
    def research_status():
        return respond(
            {
                "data": sports.store.status(),
                "forecasting": forecasts.status(),
                "credentials": {
                    "sportsdataio": bool(settings.sportsdataio_api_key),
                    "odds_api": bool(settings.odds_api_key),
                    "production_access": settings.sportsdataio_production_access,
                },
            }
        )

    @app.post("/api/research/refresh", dependencies=[Depends(authorize)])
    async def refresh_research():
        result = await sports.refresh()
        forecasts.reload()
        scanner.forecasts.clear()
        return respond(result)

    @app.post("/api/research/train/{league}", dependencies=[Depends(authorize)])
    def train_research(league: str):
        if league not in {"NFL", "NBA"}:
            raise HTTPException(422, "NFL or NBA required")
        result = forecasts.train(league)
        scanner.forecasts.clear()
        return respond(result)

    @app.post("/api/paper/mark", dependencies=[Depends(authorize)])
    async def mark():
        return respond(await scanner.refresh_marks())

    @app.post("/api/live/enable", dependencies=[Depends(authorize)])
    def live_disabled():
        raise HTTPException(
            403, "Live execution is unavailable; this application supports paper trading only"
        )

    return app
