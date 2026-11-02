"""Offline SYNTHETIC research lifecycle in a NEW directory; no original account or providers."""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import httpx
import numpy as np
from app.config import Settings
from app.database import make_database
from app.domain import Level, Market, utcnow
from app.forward.evaluation import ForwardEvaluation
from app.forward.ledger import ForwardLedger
from app.forward.schema import ForwardPrediction
from app.learning.schema import LearningCheckpoint, LearningJob, ModelEntry, ShadowObservation
from app.learning.service import LearningService
from app.learning.shadow import evaluate_ready
from app.learning.storage import LearningRejected, digest
from app.main import create_app
from app.ml.service import ForecastService
from app.ml.validation import train_validated
from app.paper import PaperEngine
from app.sports.service import SportsService
from app.sports.types import Game, canonical_game_id
from sqlalchemy import select

LABEL = "SYNTHETIC-LOCAL-READINESS-ONLY"


class OfflineClient:
    async def close(self):
        pass

    def __getattr__(self, name):
        raise AssertionError("External market access prohibited in synthetic simulation")


def games(league, year, count):
    pairs = (
        [("PHI", "DAL")]
        if league == "NFL"
        else [("BOS", "NYK"), ("MIL", "CHI"), ("LAL", "SAC"), ("DEN", "DAL")]
    )
    rng = np.random.default_rng(year)
    result = []
    for i in range(count):
        day, pair = divmod(i, len(pairs))
        home, away = pairs[pair][:: -1 if day % 2 else 1]
        start = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=day, hours=pair)
        win = rng.random() < (0.2 if day % 2 else 0.8)
        result.append(
            Game(
                game_id=canonical_game_id(league, start.date(), away, home),
                league=league,
                season=year,
                game_date=start.date(),
                starts_at=start,
                home_team=home,
                away_team=away,
                home_score=(28 if win else 10) if league == "NFL" else (110 if win else 90),
                away_score=14 if league == "NFL" else 100,
                status="final",
                result_available_at=start + timedelta(hours=6),
                source=LABEL,
                observed_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        )
    return result


async def exercise(root):
    started = time.monotonic()
    research = root / "research"
    research.mkdir()
    (research / "SYNTHETIC-ONLY.txt").write_text(LABEL + "; NEVER DEPLOY THESE MODELS\n")
    baseline = {
        league: [g for year in range(2016, 2024) for g in games(league, year, size)]
        for league, size in [("NFL", 200), ("NBA", 800)]
    }
    for league, rows in baseline.items():
        print("Training isolated synthetic baseline", league, flush=True)
        train_validated(rows, league, research / "models", folds=1, as_of=datetime(2025, 1, 1, tzinfo=UTC))
    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + str(root / "SYNTHETIC.db"),
        research_directory=str(research),
        background_workers_enabled=False,
        learning_collect_seconds=86400,
        learning_review_seconds=604800,
        odds_api_key="",
        sportsdataio_api_key="",
        sportsdataio_production_access=False,
        control_token="SYNTHETIC-LOCAL-READINESS-CONTROL-ONLY-12345678",
    )
    engine, sessions = make_database(cfg.database_url)
    paper = PaperEngine(engine, sessions, D(1000))
    paper.halt()  # NEW synthetic account only; never reads the original account.
    sports = SportsService(cfg, sessions)
    for league, rows in baseline.items():
        sports.store.save("game", rows, LABEL)
        print("Synthetic collection seeded", league, len(rows), flush=True)
    forecasts = ForecastService(cfg, sports.store)
    clock = [utcnow() + timedelta(seconds=5)]
    origin = clock[0]
    svc = LearningService(
        engine, sessions, cfg, sports, forecasts, clock=lambda: clock[0], refresh_providers=False
    )
    forecasts.registry = svc.registry
    forecasts.reload()
    champions = {league: svc.registry.current(league) for league in baseline}

    def jobs():
        with sessions() as s:
            return list(s.scalars(select(LearningJob)))

    async def tick(day):
        clock[0] = origin + timedelta(days=day)
        svc.claim()
        svc.running = True
        await svc.tick()

    print("Checking initial daily/weekly schedule", flush=True)
    await tick(0)
    with sessions() as s:
        assert all(s.get(LearningCheckpoint, league).new_games == 0 for league in baseline)
    assert not jobs()
    initial_collection = svc.status()["last_collection"]
    await tick(0)
    assert svc.status()["last_collection"] == initial_collection
    for league, count in [("NFL", 31), ("NBA", 99)]:
        sports.store.save("game", games(league, 2024, count), LABEL)
    await tick(1)
    assert svc.status()["last_collection"] != initial_collection and not jobs()
    print("Checking below-threshold weekly review", flush=True)
    await tick(7)
    gates = {league: svc.schedule(league) for league in baseline}
    assert all(row["status"] == "insufficient_new_data" for row in gates.values())
    for league, count in [("NFL", 32), ("NBA", 100)]:
        sports.store.save("game", games(league, 2024, count)[-1:], LABEL)
    await tick(8)
    assert not jobs(), "Daily collection must not bypass weekly eligibility"
    print("Unchanged 32/100 thresholds reached; running bounded offline experiments", flush=True)
    await tick(14)
    await tick(14)
    completed = jobs()
    assert len(completed) == 2 and all(row.status == "completed" for row in completed)
    with sessions() as s:
        candidates = list(s.scalars(select(ModelEntry).where(ModelEntry.job_id.is_not(None))))
    assert len(candidates) == 8
    evaluate_ready(svc)
    forward = ForwardLedger(svc, forecasts, clock=lambda: clock[0])
    evaluation = ForwardEvaluation(forward, cfg)
    evaluation.evaluate()
    forecasts.reload()
    for league, home, away in [("NFL", "PHI", "DAL"), ("NBA", "BOS", "NYK")]:
        start = clock[0] + timedelta(days=1)
        game = Game(
            game_id=canonical_game_id(league, start.date(), away, home),
            league=league,
            season=start.year,
            game_date=start.date(),
            starts_at=start,
            home_team=home,
            away_team=away,
            status="scheduled",
            source=LABEL,
        )
        sports.store.save("game", [game], LABEL)
        forecasts.reload()
        event = (
            ("KXNFLGAME-" if league == "NFL" else "KXNBAGAME-")
            + start.strftime("%y%b%d").upper()
            + away
            + home
        )
        market = Market(
            ticker=event + "-" + home,
            event_ticker=event,
            league=league,
            title=LABEL,
            rules="SYNTHETIC fixture only",
            rules_verified=True,
            game_id=game.game_id,
            outcome_team=home,
            status="active",
            close_time=start,
            yes_bid=D(".49"),
            yes_ask=D(".50"),
            no_bid=D(".50"),
            no_ask=D(".51"),
            fee_verified=True,
            yes_asks=[Level(price=D(".50"), quantity=100)],
            no_asks=[Level(price=D(".51"), quantity=100)],
        )
        forecast = forecasts.for_game(game, home, at=clock[0])
        svc.record_shadow(market, forecast, paper)
        forward.capture(market, forecast)
    evaluation.evaluate()
    reports = evaluation.reports()
    assert len(reports) == 8
    assert all(row["review"]["status"] == "insufficient_evidence" for row in reports)
    with sessions() as s:
        shadows = list(s.scalars(select(ShadowObservation)))
        predictions = list(s.scalars(select(ForwardPrediction)))
    assert len(shadows) == 8 and len(predictions) == 10
    assert all(row.validity == "synthetic_fixture" for row in predictions)
    assert all(not json.loads(row.payload)["execution_authority"] for row in shadows)
    assert {league: svc.registry.current(league) for league in baseline} == champions

    # No approval succeeds: verify both authentication and evidence rejection in the isolated API.
    app = create_app(cfg, client=OfflineClient())
    candidate = candidates[0]
    body = {
        "action": "approve",
        "expected_champion": champions[candidate.league]["version"],
        "expected_generation": champions[candidate.league]["generation"],
        "reason": LABEL,
    }
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client,
    ):
        path = "/api/learning/models/" + candidate.version + "/decision"
        assert (await client.post(path, json=body)).status_code == 401
        assert (
            await client.post(path, json=body, headers={"Authorization": "Bearer " + cfg.control_token})
        ).status_code == 409
        bot = (await client.get("/api/bot")).json()
        assert bot["account_halted"] and not bot["enabled"] and not bot["live_enabled"]

    # Simulate a crashed claim (no child process), then fence stale output on restart.
    svc.claim()
    payload = json.loads(completed[0].payload)
    payload["dataset_version"] = digest([LABEL, "crash-recovery-probe"])
    queued = svc.queue.enqueue("NFL", payload)
    old = svc.queue.claim(svc.owner)
    assert old["id"] == queued["id"]
    clock[0] += timedelta(days=1)
    reboot = LearningService(
        engine, sessions, cfg, sports, forecasts, clock=lambda: clock[0], refresh_providers=False
    )
    reboot.claim()
    new = reboot.queue.claim(reboot.owner)
    assert new["id"] == old["id"] and new["token"] != old["token"] and new["attempts"] == 2
    try:
        svc.queue.finish(old["id"], old["token"], result={"prohibited": "stale"})
    except LearningRejected:
        pass
    else:
        raise AssertionError("Stale output accepted")
    reboot.queue.finish(new["id"], new["token"], error_type="SYNTHETIC-no-child-probe", interrupted=True)
    reboot.control_training(False, LABEL)
    reboot.control(False, LABEL)
    await reboot.stop()
    final = LearningService(
        engine, sessions, cfg, sports, forecasts, clock=lambda: clock[0], refresh_providers=False
    )
    assert not final.training_enabled() and not final.enabled()
    assert {league: final.registry.current(league) for league in baseline} == champions
    assert paper.portfolio()["halted"] and not paper.history()
    restarted_app = create_app(cfg, client=OfflineClient())
    async with (
        restarted_app.router.lifespan_context(restarted_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted_app), base_url="http://synthetic"
        ) as client,
    ):
        bot = (await client.get("/api/bot")).json()
        assert bot["account_halted"] and not bot["enabled"] and not bot["live_enabled"]
        assert not restarted_app.state.learning.enabled()
        assert not restarted_app.state.learning.training_enabled()
    result = {
        "scope": LABEL,
        "status": "passed",
        "wall_seconds": round(time.monotonic() - started, 2),
        "clock": "15 virtual days; NOT a continuous uptime test",
        "daily_collection": True,
        "weekly_eligibility": True,
        "below_threshold": gates,
        "new_game_floors": {"NFL": 32, "NBA": 100},
        "completed_experiments": 2,
        "challengers": len(candidates),
        "shadow_records": len(shadows),
        "forward_protocols": len(reports),
        "synthetic_prediction_rows": len(predictions),
        "genuine_prediction_rows": 0,
        "forward_statuses": [r["review"]["status"] for r in reports],
        "unauthenticated_approval": 401,
        "insufficient_evidence_approval": 409,
        "actual_promotions": 0,
        "paper_trades": 0,
        "halt_retained": True,
        "restart_token_fencing": True,
        "persisted_pauses": True,
        "profitability_supported": False,
        "provider_requests": 0,
    }
    (root / "evidence.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    engine.dispose()
    print(json.dumps(result, default=str), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path, help="NEW isolated directory only")
    args = parser.parse_args()
    root = args.directory.resolve()
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    asyncio.run(exercise(root))


if __name__ == "__main__":
    main()
