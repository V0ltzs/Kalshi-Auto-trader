from app.admin_limits import AdminLimits
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from test_api import TOKEN, FakeKalshi


def test_admin_limiter_expiry_and_bounded_storage():
    now = [10.0]
    limiter = AdminLimits(clock=lambda: now[0], mutations=2)
    assert limiter.retry_after("mutation") == 0
    assert limiter.retry_after("mutation") == 0
    for _ in range(100):
        assert limiter.retry_after("mutation") == 60
    assert len(limiter.events["mutation"]) == 2
    now[0] += 60
    assert limiter.retry_after("mutation") == 0


def test_admin_rate_limit_never_blocks_authenticated_stop_or_readonly_status(tmp_path, market):
    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + str(tmp_path / "isolated.db"),
        research_directory=str(tmp_path / "research"),
        control_token=TOKEN,
        background_workers_enabled=False,
        odds_api_key="",
        sportsdataio_api_key="",
    )
    app = create_app(cfg, FakeKalshi(market))
    auth = {"Authorization": "Bearer " + TOKEN}
    limiter = app.state.admin_limits
    with TestClient(app) as client:
        app.state.paper.halt()
        for _ in range(60):
            assert limiter.retry_after("mutation") == 0
        assert client.post("/api/scanner/refresh", headers=auth).status_code == 429
        assert client.get("/api/health").status_code == 200
        for _ in range(20):
            assert client.post("/api/emergency-stop").status_code == 401
        assert client.post("/api/emergency-stop").status_code == 429
        assert client.post("/api/emergency-stop", headers=auth).status_code == 200
        assert client.post("/api/bot", headers=auth, json={"enabled": False}).status_code == 200
        assert client.post("/api/learning/control", headers=auth, json={"enabled": False}).status_code == 200
        assert (
            client.post("/api/learning/training-control", headers=auth, json={"enabled": False}).status_code
            == 200
        )
        assert client.post("/api/bot", headers=auth, json={"enabled": True}).status_code == 429
        assert 1 <= int(client.post("/api/scanner/refresh", headers=auth).headers["Retry-After"]) <= 60
        assert app.state.paper.portfolio()["halted"] and not app.state.paper.history()
        assert not app.state.controller.status()["enabled"]
