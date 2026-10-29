"""Explicitly synthetic scenarios on SQLite AND real PostgreSQL. No performance evidence."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D
from threading import Event
from types import SimpleNamespace

import pytest
from app.config import Settings
from app.database import Account, ObservationSettlement, SportsRecord
from app.domain import Level, Market, utcnow
from app.forward.evaluation import ForwardEvaluation, assess_cohorts
from app.forward.ledger import ForwardLedger
from app.forward.schema import ForwardEvent, ForwardPrediction
from app.learning.service import LearningService
from app.learning.storage import LearningRejected
from app.main import create_app
from app.ml.service import ForecastService
from app.paper import PaperEngine
from app.sports.service import SportsService
from app.sports.types import Game, canonical_game_id
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from test_learning_models import phase5_fitted as _fitted
from test_learning_models import write_test_model
from test_phase4 import Books


@pytest.fixture(scope="module")
def fitted(tmp_path_factory):
    return _fitted.__wrapped__(tmp_path_factory)


@pytest.fixture
def forward_system(durable_db, tmp_path, fitted):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, D(1000))
    paper.halt()
    root = tmp_path / "research"
    meta, sha = write_test_model(fitted[0], root / "models", "nfl-synthetic-phase7-champion")
    (root / "models/nfl.active.json").write_text(
        json.dumps({"model_version": meta["model_version"], "metadata_sha256": sha})
    )
    cfg = Settings(
        _env_file=None,
        database_url=engine.url.render_as_string(hide_password=False),
        research_directory=str(root),
        background_workers_enabled=False,
        sportsdataio_api_key="",
        odds_api_key="",
        control_token="SYNTHETIC-PHASE7-CONTROL-123456789",
    )
    sports = SportsService(cfg, sessions)
    forecasts = ForecastService(cfg, sports.store)
    learning = LearningService(engine, sessions, cfg, sports, forecasts, refresh_providers=False)
    forecasts.registry = learning.registry
    start = utcnow() + timedelta(days=1)
    game = Game(
        game_id=canonical_game_id("NFL", start.date(), "DAL", "PHI"),
        league="NFL",
        season=start.year,
        game_date=start.date(),
        starts_at=start,
        home_team="PHI",
        away_team="DAL",
        status="scheduled",
        source="SYNTHETIC-ONLY",
    )
    sports.store.save("game", [game], "SYNTHETIC-ONLY")
    forecasts.reload()
    event = "KXNFLGAME-" + start.strftime("%y%b%d").upper() + "DALPHI"
    market = Market(
        ticker=event + "-PHI",
        event_ticker=event,
        league="NFL",
        title="SYNTHETIC ONLY",
        rules="Synthetic verification fixture only\n",
        rules_verified=True,
        game_id=game.game_id,
        outcome_team="PHI",
        status="active",
        close_time=start,
        yes_bid=D(".49"),
        yes_ask=D(".50"),
        no_bid=D(".50"),
        no_ask=D(".51"),
        yes_asks=[Level(price=D(".50"), quantity=100)],
        no_asks=[Level(price=D(".51"), quantity=100)],
        fee_verified=True,
    )
    ledger = ForwardLedger(learning, forecasts)
    return SimpleNamespace(
        engine=engine,
        sessions=sessions,
        paper=paper,
        learning=learning,
        forecasts=forecasts,
        ledger=ledger,
        game=game,
        market=market,
        cfg=cfg,
    )


def capture(system):
    forecast = system.forecasts.for_game(system.game, "PHI")
    return system.ledger.capture(system.market, forecast)


def finalized(system, wrong_rules=False, wrong_score=False):
    now = system.game.starts_at + timedelta(hours=8)
    system.ledger.now = lambda: now
    game = system.game.model_copy(
        update={
            "status": "final",
            "home_score": 28,
            "away_score": 17,
            "observed_at": now,
            "result_available_at": now - timedelta(hours=1),
        }
    )
    with system.sessions.begin() as s:
        row = s.get(SportsRecord, "game:" + game.game_id)
        row.payload, row.observed_at = game.model_dump_json(), now
        s.add(
            ObservationSettlement(
                ticker=system.market.ticker,
                observed_at=now,
                status="verified",
                payload=json.dumps(
                    {
                        "yes_value": "0" if wrong_score else "1",
                        "rules_sha256": "0" * 64
                        if wrong_rules
                        else hashlib.sha256(system.market.rules.encode()).hexdigest(),
                        "event_ticker": system.market.event_ticker,
                        "evidence": {"scope": "SYNTHETIC SETTLEMENT ONLY"},
                    }
                ),
            )
        )


def test_genuine_capture_code_idempotent_and_financially_isolated(forward_system):
    s = forward_system
    keys = capture(s)
    assert len(keys) == 1
    again = capture(s)
    assert again == keys
    counts = s.ledger.counts()
    assert counts["predictions"] == 1 and counts["unique_games"] == 1
    row = s.ledger.records()[0]
    assert row["provenance"] == "synthetic-test-fixture"
    assert counts["genuine_predictions"] == 0
    assert row["source"] == "SYNTHETIC-ONLY" and not row["execution_authority"]
    assert row["model_artifact_sha256"] and row["feature_values"]
    with s.sessions() as db:
        account = db.get(Account, 1)
        assert account.cash == 1000 and account.halted


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_database_prevents_prediction_overwrite_and_deletion(forward_system, operation):
    s = forward_system
    key = capture(s)[0]
    with pytest.raises(DBAPIError), s.sessions.begin() as db:
        statement = (
            update(ForwardPrediction).values(validity="tampered")
            if operation == "update"
            else delete(ForwardPrediction)
        )
        db.execute(statement.where(ForwardPrediction.key == key))
    assert s.ledger.counts()["predictions"] == 1


def test_late_and_stale_predictions_are_not_admitted(forward_system):
    s = forward_system
    forecast = s.forecasts.for_game(s.game, "PHI")
    s.ledger.now = lambda: forecast.timestamp + timedelta(seconds=16)
    assert not s.ledger.capture(s.market, forecast)
    s.ledger.now = lambda: s.game.starts_at + timedelta(seconds=1)
    late = forecast.model_copy(update={"timestamp": s.game.starts_at})
    assert not s.ledger.capture(s.market, late)
    assert s.ledger.counts()["predictions"] == 0


@pytest.mark.parametrize("fault", ["none", "rules", "score"])
def test_resolution_is_verified_append_only_and_idempotent(forward_system, fault):
    s = forward_system
    key = capture(s)[0]
    original = s.ledger.records()[0]
    assert s.ledger.resolve() == 0
    finalized(s, wrong_rules=fault == "rules", wrong_score=fault == "score")
    s.ledger.resolve()
    s.ledger.resolve()
    assert s.ledger.records()[0] == original
    with s.sessions() as db:
        events = list(db.scalars(select(ForwardEvent).where(ForwardEvent.prediction_id == key)))
    assert len(events) == 1
    assert events[0].kind == ("resolved" if fault == "none" else "conflict")
    assert s.ledger.counts()["resolved_predictions"] == (1 if fault == "none" else 0)
    if fault == "none":
        s.ledger.invalidate(key, "SYNTHETIC invalidation test", "test-actor")
        assert s.ledger.counts()["resolved_predictions"] == 0


def test_training_control_persists_separately_from_research_and_halt(forward_system):
    s = forward_system
    original = s.learning.registry.current("NFL")
    s.learning.control_training(False, "SYNTHETIC-test")
    assert s.learning.enabled() and not s.learning.training_enabled()
    with pytest.raises(LearningRejected, match="paused"):
        s.learning.schedule("NFL", manual=True)
    again = LearningService(
        s.engine, s.sessions, s.cfg, s.learning.sports, s.forecasts, refresh_providers=False
    )
    assert not again.training_enabled() and again.enabled()
    assert again.registry.current("NFL") == original and s.paper.portfolio()["halted"]


def test_operations_and_forward_controls_redact_database_failures(forward_system, monkeypatch):
    s = forward_system
    app = create_app(s.cfg, Books(s.market))
    with TestClient(app) as client:
        before = client.get("/api/portfolio").json()
        response = client.get("/api/operations")
        raw = response.json()
        assert response.status_code == 200 and raw["database"]["healthy"]
        assert raw["database"]["backend"] == s.engine.dialect.name
        assert raw["backup"] is None and raw["restoration"] is None
        assert raw["live_enabled"] is False
        assert client.post("/api/learning/training-control", json={"enabled": False}).status_code == 401
        assert client.post("/api/forward/evaluate").status_code == 401
        auth = {"Authorization": "Bearer " + s.cfg.control_token}
        assert (
            client.post("/api/learning/training-control", headers=auth, json={"enabled": False}).status_code
            == 200
        )
        assert client.get("/api/portfolio").json()["halted"] == before["halted"]

        def fail():
            raise RuntimeError("SYNTHETIC-SECRET-DO-NOT-EXPOSE")

        monkeypatch.setattr(app.state.monitoring.engine, "connect", fail)
        broken = client.get("/api/operations").json()
        assert broken["status"] == "critical" and not broken["database"]["healthy"]
        assert broken["paper"] is None and "SYNTHETIC-SECRET" not in json.dumps(broken)
        monkeypatch.undo()


def protocol():
    return {
        "primary_games": 40,
        "primary_weeks": 10,
        "holdout_games": 20,
        "holdout_weeks": 10,
        "alpha": 0.025,
    }


def synthetic_pairs(kind):
    rows = []
    base = utcnow() - timedelta(weeks=25)
    for week in range(20):
        for game in range(4 if week < 10 else 2):
            y = game % 2
            champion = 0.65 if y else 0.35
            candidate = (
                (0.98 if y else 0.02)
                if kind == "improve"
                else champion
                if kind == "same"
                else (0.1 if y else 0.9)
            )
            rows.append(
                {
                    "game_id": f"SYNTHETIC-{week}-{game}",
                    "team": "SYNTHETIC",
                    "season": 2026,
                    "starts_at": base + timedelta(weeks=week),
                    "cutoff": base + timedelta(weeks=week, hours=-1),
                    "outcome": y,
                    "candidate": candidate,
                    "champion": champion,
                    "ids": [f"a{week}-{game}", f"b{week}-{game}"],
                }
            )
    return rows


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("improve", "improvement_supported"),
        ("same", "no_statistically_convincing_difference"),
        ("regress", "challenger_regression"),
    ],
)
def test_all_evidence_classifications_are_honest_in_synthetic_cases(kind, expected):
    review = assess_cohorts(synthetic_pairs(kind), protocol())
    assert review["status"] == expected and review["frozen"]
    assert review["holdout_metrics"]["candidate"]["games"] == 20


def test_unresolved_early_games_cannot_be_skipped_or_holdout_peeked():
    rows = synthetic_pairs("improve")
    rows[0]["outcome"] = None
    review = assess_cohorts(rows, protocol())
    assert review["status"] == "insufficient_evidence" and not review["frozen"]
    assert review["holdout_metrics"] is None
    assert review["resolved_pairs"] == 59


def test_forward_policy_floors_cannot_be_lowered():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(_env_file=None, forward_primary_games=399)


def test_unreviewed_forward_gate_never_authorizes_promotion(forward_system):
    evaluation = ForwardEvaluation(forward_system.ledger, forward_system.cfg)
    assert not evaluation.approval_ready("nfl-SYNTHETIC-not-approved")


def test_low_disk_blocks_new_training_without_clearing_halt(forward_system, monkeypatch):
    s = forward_system
    job = s.learning.queue.enqueue(
        "NFL",
        {
            "dataset_version": "a" * 64,
            "champion_version": s.learning.registry.current("NFL")["version"],
            "configuration": {},
        },
    )
    monkeypatch.setattr("app.learning.queue.shutil.disk_usage", lambda path: SimpleNamespace(free=1))
    assert s.learning.queue.claim("SYNTHETIC-worker") is None
    with s.sessions() as db:
        from app.learning.schema import LearningJob

        row = db.get(LearningJob, job["id"])
        assert row.status == "queued" and row.attempts == 0
    assert s.paper.portfolio()["halted"]


def test_operational_model_snapshot_waits_for_atomic_reload(forward_system, monkeypatch):
    system = forward_system
    app = create_app(system.cfg, Books(system.market))
    forecasts = app.state.forecasts
    reached = Event()
    load = app.state.learning.registry.load

    def checked(version):
        result = load(version)
        reached.set()
        return result

    monkeypatch.setattr(app.state.learning.registry, "load", checked)
    with ThreadPoolExecutor(1) as pool:
        with forecasts.lock:
            saved = forecasts.models
            forecasts.models = {}
            future = pool.submit(app.state.monitoring.report)
            assert reached.wait(5)
            assert not future.done()
            forecasts.models = saved
        report = future.result(timeout=5)
    assert report["models"]["NFL"]["ready"]
    app.state.paper.engine.dispose()
