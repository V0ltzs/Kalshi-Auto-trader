"""Synthetic lifecycle/API/shadow fixtures; never real-data performance claims."""

import asyncio
import copy
import json
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest
from app.config import Settings
from app.database import ObservationSettlement, SportsRecord
from app.domain import utcnow
from app.kalshi import DataUnavailable
from app.learning.schema import (
    DataObservation,
    LearningCheckpoint,
    LearningJob,
    ModelEntry,
    ShadowObservation,
)
from app.learning.service import LearningService
from app.learning.shadow import paired_results
from app.learning.storage import LearningRejected
from app.main import create_app
from app.ml.service import ForecastService
from app.sports.service import SportsService
from app.sports.types import canonical_game_id
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_learning_models import phase5_fitted as _fitted
from test_learning_models import write_test_model
from test_phase4 import Books
from test_phase4 import book as _book


@pytest.fixture(scope="module")
def phase5_fitted(tmp_path_factory):
    return _fitted.__wrapped__(tmp_path_factory)


@pytest.fixture
def book(market):
    return _book.__wrapped__(market)


@pytest.fixture
def service(ledger, tmp_path, phase5_fitted):
    source, _, _ = phase5_fitted
    directory = tmp_path / "research"
    meta, sha = write_test_model(source, directory / "models", "nfl-synthetic-service-champion")
    (directory / "models/nfl.active.json").write_text(
        json.dumps({"model_version": meta["model_version"], "metadata_sha256": sha})
    )
    cfg = Settings(
        _env_file=None,
        database_url=str(ledger.engine.url),
        research_directory=str(directory),
        background_workers_enabled=False,
        odds_api_key="",
        sportsdataio_api_key="",
        control_token="SYNTHETIC-CONTROL-TOKEN-ONLY-123456789",
    )
    sports = SportsService(cfg, ledger.sessions)
    forecasts = ForecastService(cfg, sports.store)
    svc = LearningService(ledger.engine, ledger.sessions, cfg, sports, forecasts, refresh_providers=False)
    forecasts.registry = svc.registry
    forecasts.reload()
    return svc


def canonical_games(phase5_fitted):
    return [
        g.model_copy(update={"game_id": canonical_game_id(g.league, g.game_date, g.away_team, g.home_team)})
        for g in phase5_fitted[2]
    ]


async def test_daily_weekly_scheduling_deduplicates_and_ignores_paper_halt(
    service, ledger, phase5_fitted, monkeypatch
):
    svc = service
    ledger.halt()
    games = canonical_games(phase5_fitted)
    svc.sports.store.save("game", games, "SYNTHETIC-ONLY")
    before = svc.registry.current("NFL")
    svc.claim()
    svc.running = True
    calls = []

    async def run(job):
        calls.append(job["id"])
        svc.queue.finish(job["id"], job["token"], result={"scope": "SYNTHETIC-SCHEDULER-TEST"})

    monkeypatch.setattr(svc, "run_job", run)
    await svc.tick()
    await svc.tick()
    assert len(calls) == 1 and svc.status()["jobs"][0]["status"] == "completed"
    assert svc.registry.current("NFL") == before and ledger.portfolio()["halted"]
    with svc.registry.tx() as s:
        cp = s.get(LearningCheckpoint, "NFL")
        cp.new_games = 0
    assert svc.schedule("NFL")["status"] == "insufficient_new_data"
    assert svc.schedule("NFL", manual=True)["id"] == calls[0]
    await svc.stop()


async def test_pause_is_independent_and_checkpoint_survives_restart(service, ledger):
    svc = service
    svc.claim()
    svc.running = True
    ledger.halt()
    before = svc.registry.current("NFL")
    svc.control(False, "synthetic-test")
    await svc.tick()
    assert svc.status()["jobs"] == [] and ledger.portfolio()["halted"]
    await svc.collect(refresh=False)
    await svc.stop()
    reboot = LearningService(
        svc.engine, svc.sessions, svc.settings, svc.sports, svc.forecasts, refresh_providers=False
    )
    assert not reboot.status()["enabled"] and reboot.registry.current("NFL") == before
    assert len(reboot.status()["checkpoints"]) == 2 and ledger.portfolio()["halted"]


async def test_interrupted_ingestion_keeps_batches_and_restart_has_no_duplicates(
    service, phase5_fitted, monkeypatch
):
    import app.learning.service as module

    svc = service
    games = canonical_games(phase5_fitted)
    monkeypatch.setattr(
        svc.sports.store, "records", lambda kind, league: games if kind == "game" and league == "NFL" else []
    )
    real = module.record_observation
    count = [0]

    def interrupted(*args, **kwargs):
        count[0] += 1
        if count[0] == 501:
            raise ValueError("Synthetic interruption")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "record_observation", interrupted)
    with pytest.raises(ValueError):
        await svc.collect(False)
    with svc.sessions() as s:
        assert s.scalar(select(func.count()).select_from(DataObservation)) == 500
    monkeypatch.setattr(module, "record_observation", real)
    await svc.collect(False)
    with svc.sessions() as s:
        assert s.scalar(select(func.count()).select_from(DataObservation)) == len(games)


async def test_shutdown_during_training_kills_child_and_retains_queued_checkpoint(service, monkeypatch):
    svc = service
    svc.claim()
    svc.running = True
    payload = {
        "dataset_version": "a" * 64,
        "champion_version": svc.registry.current("NFL")["version"],
        "configuration": {},
        "input_file": "not-used",
    }
    svc.queue.enqueue("NFL", payload)
    job = svc.queue.claim(svc.owner)
    create = asyncio.create_subprocess_exec

    async def sleeping(*args, **kwargs):
        return await create(sys.executable, "-c", "import time; time.sleep(120)", start_new_session=True)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", sleeping)
    task = asyncio.create_task(svc.run_job(job))
    svc.tasks = [task]
    for _ in range(100):
        if svc.process:
            break
        await asyncio.sleep(0.01)
    process = svc.process
    assert process is not None
    await svc.stop()
    assert process.returncode is not None
    with svc.sessions() as s:
        row = s.get(LearningJob, job["id"])
        assert row.status == "queued" and row.token is None
    assert svc.registry.current("NFL")["generation"] == 1


async def test_training_timeout_retries_without_model_activation(service, monkeypatch):
    svc = service
    svc.claim()
    svc.running = True
    svc.settings.learning_training_timeout_seconds = 0.05
    payload = {
        "dataset_version": "d" * 64,
        "champion_version": svc.registry.current("NFL")["version"],
        "configuration": {},
        "input_file": "not-used",
    }
    svc.queue.enqueue("NFL", payload)
    job = svc.queue.claim(svc.owner)
    create = asyncio.create_subprocess_exec

    async def sleeping(*args, **kwargs):
        return await create(sys.executable, "-c", "import time; time.sleep(120)", start_new_session=True)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", sleeping)
    await svc.run_job(job)
    with svc.sessions() as s:
        assert s.get(LearningJob, job["id"]).status == "queued"
    assert svc.registry.current("NFL")["generation"] == 1 and "TimeoutError" in svc.status()["error"]
    await svc.stop()


def test_research_api_auth_and_failed_approval_do_not_modify_champion_or_halt(service, ledger, book):
    svc = service
    app = create_app(svc.settings, client=Books(book))
    app.state.paper.halt()
    with TestClient(app) as client:
        state = client.get("/api/learning").json()
        before = state["champions"]["NFL"]
        assert state["live_enabled"] is False and state["automatic_promotion"] is False
        for path, body in [
            ("/api/learning/control", {"enabled": True}),
            ("/api/learning/collect", {}),
            ("/api/learning/train/NFL", {}),
            ("/api/learning/evaluate", {}),
            (
                "/api/learning/models/not-real/decision",
                {
                    "action": "approve",
                    "expected_champion": before["version"],
                    "expected_generation": 1,
                    "reason": "Synthetic test",
                },
            ),
        ]:
            assert client.post(path, json=body).status_code == 401
        auth = {"Authorization": "Bearer " + svc.settings.control_token}
        assert (
            client.post(
                "/api/learning/models/not-real/decision",
                json={
                    "action": "approve",
                    "expected_champion": before["version"],
                    "expected_generation": 1,
                    "reason": "Synthetic test",
                },
                headers=auth,
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/learning/control", json={"enabled": False, "probability_threshold": 0.85}, headers=auth
            ).status_code
            == 422
        )
        assert client.post("/api/research/train/NFL", headers=auth).status_code == 409
        after = client.get("/api/learning").json()
        assert after["champions"]["NFL"] == before and client.get("/api/portfolio").json()["halted"]
        assert svc.settings.control_token not in json.dumps(after)
        assert client.post("/api/live/enable", headers=auth).status_code == 403


def make_shadow(service, ledger, *, payout="1", future=False):
    from test_learning_storage import game

    now = utcnow()
    g = game(now)
    cutoff = g.starts_at - timedelta(hours=1)
    version = "nfl-synthetic-shadow-target"
    entry = SimpleNamespace(version=version, created_at=cutoff - timedelta(days=1))
    raw = {
        "champion_generation": 1,
        "game_starts_at": g.starts_at.isoformat(),
        "target_team": g.home_team,
        "champion": {"timestamp": cutoff.isoformat(), "calibrated_probability": ".7"},
        "challenger": {
            "timestamp": (now + timedelta(hours=1) if future else cutoff).isoformat(),
            "calibrated_probability": ".8",
        },
    }
    with ledger.sessions.begin() as s:
        s.add(
            SportsRecord(
                key="game:" + g.game_id,
                kind="game",
                league="NFL",
                observed_at=now,
                payload=g.model_dump_json(),
            )
        )
        s.add(
            ObservationSettlement(
                ticker="SYNTHETIC-TICKER",
                observed_at=now,
                status="verified",
                payload=json.dumps({"yes_value": payout}),
            )
        )
        s.add(
            ShadowObservation(
                key="a" * 64,
                league="NFL",
                game_id=g.game_id,
                ticker="SYNTHETIC-TICKER",
                observed_at=cutoff,
                champion_version="synthetic-baseline",
                challenger_version=version,
                payload=json.dumps(raw),
            )
        )
    return entry, {"champion_version": "synthetic-baseline", "champion_generation": 1}, now, g, raw


@pytest.mark.parametrize("fault", ["none", "future", "partial", "conflict", "stale_registration"])
def test_shadow_outcomes_require_same_cutoff_verified_scores_and_post_registration(service, ledger, fault):
    entry, evidence, now, g, raw = make_shadow(
        service,
        ledger,
        payout=".37" if fault == "partial" else "0" if fault == "conflict" else "1",
        future=fault == "future",
    )
    if fault == "stale_registration":
        entry.created_at = now
    pairs, excluded = paired_results(ledger.sessions, entry, evidence, now)
    assert len(pairs) == (1 if fault == "none" else 0)
    if fault == "conflict":
        assert excluded["score_settlement_conflict"] == 1


def test_challenger_registration_is_atomic_and_does_not_promote(service, phase5_fitted, tmp_path):
    svc = service
    svc.claim()
    source = phase5_fitted[0]
    payload = {
        "dataset_version": "a" * 64,
        "champion_version": svc.registry.current("NFL")["version"],
        "champion_generation": 1,
        "configuration": {},
    }
    svc.queue.enqueue("NFL", payload)
    job = svc.queue.claim(svc.owner)
    candidates = []
    for i in range(2):
        meta, sha = write_test_model(source, tmp_path / "output", f"nfl-synthetic-job-{i}", job["id"])
        candidates.append({"version": meta["model_version"], "metadata_sha256": sha})
    # A malformed cohort cannot publish even its first valid model.
    bad = copy.deepcopy(candidates)
    bad[1]["metadata_sha256"] = "0" * 64
    with pytest.raises(DataUnavailable):
        svc.registry.register(
            "NFL",
            job["id"],
            tmp_path / "output",
            bad,
            payload["champion_version"],
            token=job["token"],
            result={},
        )

    with svc.sessions() as s:
        assert s.scalar(select(func.count()).select_from(ModelEntry)) == 1
    registered = svc.registry.register(
        "NFL",
        job["id"],
        tmp_path / "output",
        candidates,
        payload["champion_version"],
        token=job["token"],
        result={},
    )
    assert len(registered) == 2 and svc.registry.current("NFL")["generation"] == 1
    with svc.sessions() as s:
        assert s.get(LearningJob, job["id"]).status == "completed"
    with pytest.raises(LearningRejected):
        svc.registry.register(
            "NFL",
            job["id"],
            tmp_path / "output",
            candidates,
            payload["champion_version"],
            token=job["token"],
            result={},
        )


@pytest.mark.parametrize("serialized", [True, False])
async def test_public_feed_timestamp_accepts_real_iso_metadata(service, monkeypatch, serialized):
    from unittest.mock import AsyncMock

    svc = service
    svc.refresh_providers = True
    now = utcnow()
    feeds = [
        {
            "source": "public-history-" + league,
            "status": "ok",
            "observed_at": now.isoformat() if serialized else now,
        }
        for league in ["NFL", "NBA"]
    ]
    monkeypatch.setattr(svc.sports.store, "status", lambda: {"feeds": feeds})
    refresh = AsyncMock(side_effect=AssertionError("Fresh source should not be downloaded again"))
    monkeypatch.setattr(svc.sports, "refresh", refresh)
    result = await svc.collect()
    assert set(result) == {"NFL", "NBA"}
    refresh.assert_not_called()


async def test_shadow_records_use_same_cutoff_and_cannot_authorize_execution(service, ledger, phase5_fitted):
    from decimal import Decimal as D

    from app.domain import Level, Market
    from app.sports.types import Game

    svc = service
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
    svc.sports.store.save("game", [game], "SYNTHETIC-ONLY")
    svc.forecasts.reload()
    base = svc.registry.current("NFL")
    meta, sha = write_test_model(phase5_fitted[0], svc.registry.directory, "nfl-synthetic-shadow")
    with svc.registry.tx() as s:
        s.add(
            ModelEntry(
                version=meta["model_version"],
                league="NFL",
                created_at=utcnow(),
                status="shadow",
                metadata_sha256=sha,
                metadata_json=json.dumps(meta),
                evidence=json.dumps(
                    {"champion_version": base["version"], "champion_generation": 1, "recommended": False}
                ),
            )
        )
    event = "KXNFLGAME-" + start.strftime("%y%b%d").upper() + "DALPHI"
    market = Market(
        ticker=event + "-PHI",
        event_ticker=event,
        league="NFL",
        title="SYNTHETIC ONLY",
        rules="Synthetic fixture rules",
        rules_verified=True,
        game_id=game.game_id,
        outcome_team="PHI",
        status="active",
        close_time=start,
        yes_bid=D(".49"),
        yes_ask=D(".5"),
        no_bid=D(".5"),
        no_ask=D(".51"),
        yes_asks=[Level(price=D(".5"), quantity=100)],
        no_asks=[Level(price=D(".51"), quantity=100)],
        fee_verified=True,
    )
    forecast = svc.forecasts.for_game(game, "PHI")
    ledger.halt()
    svc.record_shadow(market, forecast, ledger)
    svc.record_shadow(market, forecast, ledger)
    with svc.sessions() as s:
        rows = list(s.scalars(select(ShadowObservation)))
    assert len(rows) == 1
    raw = json.loads(rows[0].payload)
    assert raw["champion"]["timestamp"] == raw["challenger"]["timestamp"]
    assert not raw["execution_authority"] and not raw["hypothetical_sides"]["yes"]["eligible_at_observation"]
    assert raw["hypothetical_sides"]["yes"]["ev"] is not None
    assert ledger.portfolio()["halted"] and not ledger.history()


def test_future_observed_schedule_is_not_loaded_for_runtime_forecasts(service):
    from test_learning_storage import game

    now = utcnow()
    future = game(now)
    future.observed_at = now + timedelta(days=1)
    service.sports.store.save("game", [future], "SYNTHETIC-FUTURE")
    service.forecasts.reload()
    assert not service.forecasts.games["NFL"]
