from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

TOKEN = "phase-four-test-control-token-32-chars"
AUTH = {"Authorization": "Bearer " + TOKEN}


class Client:
    def __init__(self, market):
        self.market = market

    async def scan(self):
        return [self.market]

    async def executable_market(self, ticker):
        return self.market

    async def close(self):
        pass


def test_authenticated_controls_and_restart(tmp_path, market):
    settings = Settings(
        database_url="sqlite:///" + str(tmp_path / "auto.db"),
        control_token=TOKEN,
        research_directory=str(tmp_path / "research"),
        book_samples_per_league=0,
    )
    app = create_app(settings, Client(market))
    with TestClient(app) as api:
        assert not api.get("/api/trading").json()["enabled"]
        for path in ["/api/trading/start", "/api/trading/stop", "/api/emergency-stop"]:
            assert api.post(path).status_code == 401
        assert api.post("/api/trading/start", headers=AUTH).json()["enabled"]
        assert api.post("/api/trading/stop", headers=AUTH).json()["enabled"] is False
        assert api.get("/api/scanner").json()["running"]
        assert api.post("/api/emergency-stop", headers=AUTH).json()["halted"]
        assert api.post("/api/trading/start", headers=AUTH).status_code == 409
        assert api.get("/api/performance?period=7d").json()["weekly_pnl"] is None
        assert api.get("/api/performance?period=invalid").status_code == 422
        assert api.post("/api/live/enable", headers=AUTH).status_code == 403
    restarted = create_app(settings, Client(market))
    with TestClient(restarted) as api:
        assert not api.get("/api/trading").json()["enabled"]
        assert api.get("/api/portfolio").json()["halted"]


def test_snapshot_history_and_both_sides(tmp_path, market):
    from app.database import MarketSnapshot, Prediction
    from sqlalchemy import func, select

    settings = Settings(
        database_url="sqlite:///" + str(tmp_path / "scan.db"),
        control_token=TOKEN,
        research_directory=str(tmp_path / "research"),
    )
    app = create_app(settings, Client(market))
    with TestClient(app) as api:
        assert api.post("/api/scanner/refresh", headers=AUTH).status_code == 200
        rows = api.get("/api/markets?both_sides=true&category=NFL").json()["items"]
        assert {row["side"] for row in rows} == {"yes", "no"}
        assert all(row["liquidity"] > 0 for row in rows)
        with app.state.paper.sessions() as s:
            assert s.scalar(select(func.count()).select_from(MarketSnapshot)) == 1
            assert s.scalar(select(func.count()).select_from(Prediction)) == 1
        assert not api.get("/api/trading").json()["enabled"]


def test_emergency_from_replaced_backend_remains_global(tmp_path, market):
    settings = Settings(
        database_url="sqlite:///" + str(tmp_path / "global-halt.db"),
        control_token=TOKEN,
        research_directory=str(tmp_path / "research"),
        book_samples_per_league=0,
    )
    first = create_app(settings, Client(market))
    second = create_app(settings, Client(market))
    second.state.control.change(True)
    with TestClient(first) as api:
        assert api.post("/api/emergency-stop", headers=AUTH).status_code == 200
        assert second.state.paper.portfolio()["halted"]
        assert not second.state.control.status()["enabled"]
    second.state.paper.engine.dispose()
