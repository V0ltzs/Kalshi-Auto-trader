from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

TOKEN = "test-control-token-at-least-24-characters"


class FakeKalshi:
    def __init__(self, market):
        self.market = market

    async def scan(self):
        return [self.market]

    async def executable_market(self, ticker):
        return self.market

    async def close(self):
        pass


def test_api_workflow_and_live_prohibition(tmp_path, market):
    app = create_app(
        Settings(database_url="sqlite:///" + str(tmp_path / "api.db"), control_token=TOKEN),
        FakeKalshi(market),
    )
    auth = {"Authorization": "Bearer " + TOKEN}
    with TestClient(app) as client:
        assert client.get("/api/health").json()["live_enabled"] is False
        assert client.get("/api/portfolio").json()["reserve"] == "300.0000"
        assert client.post("/api/scanner/refresh").status_code == 401
        assert client.post("/api/scanner/refresh", headers=auth).status_code == 200
        rows = client.get("/api/markets").json()["items"]
        assert len(rows) == 1 and not rows[0]["eligible"] and rows[0]["recommended_quantity"] == 0
        req = {
            "request_id": "api-test-order",
            "ticker": market.ticker,
            "side": "yes",
            "quantity": 2,
            "limit_price": ".50",
            "acknowledge_provisional": True,
        }
        assert client.post("/api/paper/orders", json=req, headers=auth).status_code == 200
        assert len(client.get("/api/trades").json()) == 1
        assert client.post("/api/live/enable", headers=auth).status_code == 403
        assert client.post("/api/emergency-stop", headers=auth).json()["halted"]
        req["request_id"] = "api-test-order-2"
        assert client.post("/api/paper/orders", json=req, headers=auth).status_code == 409
        assert client.post("/api/paper/resume", headers=auth).status_code == 200


def test_controls_fail_closed_without_token(tmp_path, market):
    app = create_app(
        Settings(database_url="sqlite:///" + str(tmp_path / "api.db"), control_token=""), FakeKalshi(market)
    )
    with TestClient(app) as client:
        assert client.post("/api/emergency-stop").status_code == 503


def test_scanner_failure_halts_and_clears_data(tmp_path, market):
    class Broken(FakeKalshi):
        async def scan(self):
            raise RuntimeError("network unavailable")

    app = create_app(
        Settings(database_url="sqlite:///" + str(tmp_path / "api.db"), control_token=TOKEN), Broken(market)
    )
    with TestClient(app) as client:
        assert (
            client.post("/api/scanner/refresh", headers={"Authorization": "Bearer " + TOKEN}).status_code
            == 502
        )
        assert client.get("/api/portfolio").json()["halted"]
        assert client.get("/api/markets").json()["items"] == []


def test_market_pagination_and_query_validation(tmp_path, market):
    app = create_app(
        Settings(database_url="sqlite:///" + str(tmp_path / "api.db"), control_token=TOKEN),
        FakeKalshi(market),
    )
    with TestClient(app) as client:
        auth = {"Authorization": "Bearer " + TOKEN}
        assert client.post("/api/scanner/refresh", headers=auth).status_code == 200
        page = client.get("/api/markets?limit=1&offset=0&search=NFL").json()
        assert page["total"] == 1 and len(page["items"]) == 1
        assert client.get("/api/markets?offset=1").json()["items"] == []
        assert client.get("/api/markets?limit=500").status_code == 422
        assert client.get("/api/markets?category=AUTO-TRADE%20ELIGIBLE").json()["items"] == []


def test_research_endpoints_require_authorization_and_remain_paper_only(tmp_path, market):
    app = create_app(
        Settings(
            database_url="sqlite:///" + str(tmp_path / "research.db"),
            control_token=TOKEN,
            research_directory=str(tmp_path / "artifacts"),
        ),
        FakeKalshi(market),
    )
    with TestClient(app) as client:
        info = client.get("/api/research").json()
        assert info["forecasting"]["price_inputs_used"] is False
        assert client.post("/api/research/train/NFL").status_code == 401
        assert client.post("/api/research/refresh").status_code == 401
        assert client.post("/api/paper/mark").status_code == 401
        assert (
            client.post("/api/live/enable", headers={"Authorization": "Bearer " + TOKEN}).status_code == 403
        )
