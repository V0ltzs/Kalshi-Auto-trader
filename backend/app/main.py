import asyncio
import hashlib
import secrets
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .admin_limits import AdminLimits, is_stopping
from .config import Settings
from .database import PaperAttempt, make_database
from .domain import BotControlRequest, PaperOrderRequest, RiskPolicyRequest, utcnow
from .execution import PaperExecution
from .fee_verification import FeeVerifier
from .finance import conservative_for, eligible, expected_value, position_size
from .forward.evaluation import ForwardEvaluation
from .forward.ledger import ForwardLedger
from .kalshi import DataUnavailable, KalshiClient
from .learning.service import LearningService
from .learning.storage import LearningRejected
from .ml.service import ForecastService
from .monitoring import Monitoring
from .operations import BotController
from .paper import PaperEngine, RiskRejected
from .performance import PerformanceService
from .research.observation import ObservationService
from .scanner import Scanner
from .settlement import SettlementService
from .sports.service import SportsService
from .supervision import WorkerSupervisor
from .workers import WorkerSuite


def respond(value):
    return JSONResponse(content=jsonable_encoder(value, custom_encoder={Decimal: str}))


def create_app(settings: Settings | None = None, client=None):
    settings = settings or Settings()
    engine, sessions = make_database(settings.database_url)
    paper = PaperEngine(engine, sessions, settings.paper_initial_cash)
    kalshi = client or KalshiClient(
        settings.kalshi_base_url,
        requests_per_second=settings.kalshi_requests_per_second,
        fee_verifier=FeeVerifier(),
    )
    sports = SportsService(settings, sessions)
    forecasts = ForecastService(settings, sports.store)
    learning = LearningService(
        engine, sessions, settings, sports, forecasts, refresh_providers=client is None
    )
    forecasts.registry = learning.registry
    forecasts.training_request = lambda league: learning.schedule(
        league, actor="authenticated-legacy-training-api", manual=True
    )
    forecasts.reload()
    forward = ForwardLedger(learning, forecasts)
    forward_evaluation = ForwardEvaluation(forward, settings)
    forward_evaluation.register()
    learning.registry.forward_gate = forward_evaluation.approval_ready
    scanner = Scanner(
        kalshi,
        sessions,
        paper,
        settings.scan_interval_seconds,
        settings.scan_series if client is None else None,
        forecaster=forecasts,
        sports=sports if client is None else None,
    )
    controller = BotController(paper, settings)
    execution = PaperExecution(kalshi, paper, settings, forecasts, scanner.refresh_marks, controller)
    scanner.managed, scanner.controller, scanner.execution, scanner.max_slippage = (
        True,
        controller,
        execution,
        settings.paper_max_slippage,
    )
    scanner.learning = learning
    scanner.forward = forward
    performance = PerformanceService(paper)
    settlement = SettlementService(kalshi, paper, forecasts, sports.store)
    workers = WorkerSuite(
        controller, scanner, settlement, sports, forecasts, settings, provider_refresh=client is None
    )
    workers.forward, workers.forward_evaluation = forward, forward_evaluation
    monitoring = Monitoring(
        engine, sessions, workers, learning, forecasts, sports, scanner, forward, forward_evaluation
    )

    @asynccontextmanager
    async def lifespan(app):
        supervisor_task = None
        try:
            workers.start()
            await learning.start()
            if settings.background_workers_enabled and settings.worker_supervision_enabled:
                supervisor_task = asyncio.create_task(
                    WorkerSupervisor(workers, learning, settings).run(), name="worker-supervisor"
                )
            yield
        finally:
            if supervisor_task:
                supervisor_task.cancel()
                await asyncio.gather(supervisor_task, return_exceptions=True)
            await learning.stop()
            await workers.stop()
            await kalshi.close()
            engine.dispose()

    app = FastAPI(title="Kalshi Quant AI — Paper Research", version="0.1.0", lifespan=lifespan)
    app.state.paper, app.state.scanner = paper, scanner
    app.state.sports, app.state.forecasts = sports, forecasts
    app.state.learning = learning
    app.state.forward, app.state.forward_evaluation, app.state.monitoring = (
        forward,
        forward_evaluation,
        monitoring,
    )
    app.state.controller, app.state.execution, app.state.workers = controller, execution, workers
    observation = ObservationService(paper, forecasts, sports, workers)

    admin_limits = AdminLimits()
    app.state.admin_limits = admin_limits

    async def authorize(request: Request, authorization: str | None = Header(default=None)):
        if len(settings.control_token) < 24:
            raise HTTPException(503, "Set CONTROL_TOKEN to at least 24 characters before using controls")
        supplied = (authorization or "").removeprefix("Bearer ")
        if not secrets.compare_digest(supplied, settings.control_token):
            retry = admin_limits.retry_after("failure")
            if retry:
                raise HTTPException(
                    429, "Administrative authentication rate limit", headers={"Retry-After": str(retry)}
                )
            raise HTTPException(401, "Valid control token required")
        if not await is_stopping(request):
            retry = admin_limits.retry_after("mutation")
            if retry:
                raise HTTPException(
                    429, "Administrative mutation rate limit", headers={"Retry-After": str(retry)}
                )
        return "control-token:" + hashlib.sha256(supplied.encode()).hexdigest()[:16]

    from .learning.api import router as learning_router

    app.include_router(learning_router(learning, authorize, forecasts, scanner, respond))

    @app.exception_handler(LearningRejected)
    async def learning_error(request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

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
        state, jobs = controller.status(), workers.status()
        return {
            "status": "degraded" if jobs["degraded"] or not state["worker_alive"] else "ok",
            "mode": "paper",
            "live_enabled": False,
            "model": "independent-sports" if forecasts.models else "unavailable",
            "worker_alive": state["worker_alive"],
            "automatic_paper_enabled": state["enabled"],
            "jobs": jobs,
        }

    @app.get("/api/operations")
    def operational_status():
        return respond(monitoring.report())

    @app.get("/api/forward")
    def forward_status(limit: int = Query(default=50, ge=1, le=200)):
        return respond(
            {
                "counts": forward.counts(),
                "items": forward.records(limit),
                "comparisons": forward_evaluation.reports(),
                "execution_authority": False,
            }
        )

    @app.post("/api/forward/evaluate", dependencies=[Depends(authorize)])
    def forward_evaluate():
        forward.resolve()
        forward_evaluation.evaluate()
        return respond({"counts": forward.counts(), "comparisons": forward_evaluation.reports()})

    from pydantic import BaseModel, ConfigDict, Field

    class Invalidation(BaseModel):
        model_config = ConfigDict(extra="forbid")
        reason: str = Field(min_length=3, max_length=500)

    @app.post("/api/forward/{prediction_id}/invalidate")
    def invalidate_prediction(prediction_id: str, body: Invalidation, actor=Depends(authorize)):
        return {
            "event_id": forward.invalidate(prediction_id, body.reason, actor),
            "prediction_overwritten": False,
        }

    @app.get("/api/bot")
    def bot_status():
        return respond({**controller.status(), "jobs": workers.status()})

    @app.post("/api/bot", dependencies=[Depends(authorize)])
    async def bot_control(body: BotControlRequest):
        result = controller.set_enabled(body.enabled, body.scan_interval_seconds)
        scanner.interval = result["scan_interval_seconds"]
        if body.enabled:
            scanner.start()
            workers.wake("analysis")
        return respond({**result, "jobs": workers.status()})

    @app.get("/api/performance")
    def performance_report(window: str = Query(default="24h", pattern="^(24h|7d|30d|all)$")):
        return respond(performance.report(window))

    @app.get("/api/paper/attempts")
    def attempts():
        with sessions() as session:
            return respond(
                [
                    {
                        "request_id": a.request_id,
                        "created_at": a.created_at,
                        "completed_at": a.completed_at,
                        "status": a.status,
                        "reason": a.reason,
                    }
                    for a in session.scalars(
                        select(PaperAttempt).order_by(PaperAttempt.created_at.desc()).limit(100)
                    )
                ]
            )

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
        forecast = (
            forecasts.forecast(market)
            if details
            else scanner.forecasts.get(market.ticker) or forecasts.forecast(market)
        )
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
                levels[0].quantity if levels else 0,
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
            "sportsbook_consensus": scanner.consensuses.get(market.ticker)
            if scanner.consensuses.get(market.ticker, {}).get("valid_until", utcnow()) > utcnow()
            else None,
            "sports": forecasts.game_details(forecasts.match(market))
            if details and market.game_id and forecasts.match(market)
            else None,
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

    @app.get("/api/opportunities")
    def opportunity_groups(category: str = "eligible", limit: int = Query(default=100, ge=1, le=200)):
        snap = paper.portfolio()
        rows = [
            opportunity(market, side, snap) for market in scanner.markets.values() for side in ("yes", "no")
        ]

        def belongs(row, group):
            if group in {"NFL", "NBA"}:
                return row["market"].league == group
            if group == "high":
                return row["conservative_probability"] >= Decimal(".95")
            if group == "positive":
                return bool(row["ev"] and row["ev"]["expected_roi"] > 0)
            return row["eligible"] if group == "eligible" else not row["eligible"]

        if category not in {"high", "positive", "NFL", "NBA", "eligible", "rejected"}:
            raise HTTPException(422, "Unknown opportunity group")
        counts = {
            g: sum(belongs(row, g) for row in rows)
            for g in ["high", "positive", "NFL", "NBA", "eligible", "rejected"]
        }
        selected = [r for r in rows if belongs(r, category)]
        selected.sort(
            key=lambda r: (
                r["eligible"],
                r["conservative_probability"],
                r["ev"]["expected_roi"] if r["ev"] else Decimal(-999),
            ),
            reverse=True,
        )
        return respond(
            {
                "counts": counts,
                "items": selected[:limit],
                "total": len(selected),
                "coverage": scanner.book_coverage,
            }
        )

    @app.get("/api/markets/{ticker}")
    async def detail(ticker: str):
        return respond(opportunity(await kalshi.executable_market(ticker), details=True))

    @app.post("/api/scanner/start", dependencies=[Depends(authorize)])
    async def start():
        scanner.start()
        workers.wake("analysis")
        return scanner.status()

    @app.post("/api/scanner/stop", dependencies=[Depends(authorize)])
    async def stop():
        controller.disable("Scanner stopped: automatic paper trading OFF")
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
        await scanner.refresh_marks()
        forecast = forecasts.forecast(market)
        return respond(await execution.submit(body, market, forecast))

    @app.post("/api/paper/reconcile", dependencies=[Depends(authorize)])
    async def reconcile():
        return respond({"settled": await settlement.reconcile()})

    @app.post("/api/emergency-stop", dependencies=[Depends(authorize)])
    async def emergency_stop():
        controller.latch_halt()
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
        result = paper.resume()
        controller.emergency_latched = False
        return respond(result)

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

    @app.get("/api/research/observation")
    def observation_status(days: int = Query(default=7)):
        try:
            return respond(observation.report(days))
        except ValueError:
            raise HTTPException(422, "7, 14 or 30 days required") from None

    @app.get("/api/research/watchlist")
    def research_watchlist(
        minimum_probability: float = 0.85,
        league: str = "ALL",
        sort: str = "probability",
        search: str = "",
        rejection: str = "ALL",
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
    ):
        try:
            return respond(
                observation.watchlist(minimum_probability, league, sort, search, rejection, offset, limit)
            )
        except ValueError:
            raise HTTPException(422, "Invalid research watchlist filters") from None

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
