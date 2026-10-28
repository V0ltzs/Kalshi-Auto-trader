"""Bounded genuine-data learning/quote validation in a NEW isolated halted account."""

import argparse
import asyncio
import json
import secrets
import time
from pathlib import Path

import httpx
from app.config import Settings
from app.database import FeedRun, SportsRecord, make_database
from app.domain import utcnow
from app.learning.schema import LearningJob, ModelEntry
from app.main import create_app
from app.ml.artifacts import restore_bundle
from smoke_phase5 import financial_state
from sqlalchemy import create_engine, insert, select


async def exercise(cfg, directory, seconds, bundle, bundle_sha, evidence):
    source = create_engine(cfg.database_url)
    before = financial_state(source)
    evidence["retained_before"] = before
    db = "sqlite:///" + str(directory / "isolated.db")
    engine, sessions = make_database(db)
    try:
        with source.connect() as c, engine.begin() as target:
            for cls in [SportsRecord, FeedRun]:
                rows = [dict(r) for r in c.execute(select(cls.__table__)).mappings()]
                if rows:
                    target.execute(insert(cls), rows)
        restored = restore_bundle(bundle, directory / "research/models", bundle_sha)
        isolated = Settings(
            _env_file=None,
            database_url=db,
            research_directory=str(directory / "research"),
            control_token=secrets.token_urlsafe(32),
            scan_series=["KXNFLGAME", "KXNBAGAME"],
            scan_interval_seconds=30,
            book_snapshots_per_cycle=2,
            learning_poll_seconds=2,
            learning_review_seconds=60,
            learning_daily_seconds=60,
            # Research eligibility only: exercise genuine new NBA data promptly.
            # All paper execution limits and uncertainty floors remain unchanged.
            learning_min_new_games_nba=1,
            learning_min_new_games_nfl=1,
            odds_api_key=cfg.odds_api_key,
            sportsdataio_api_key=cfg.sportsdataio_api_key,
            sportsdataio_production_access=cfg.sportsdataio_production_access,
        )
        app = create_app(isolated)
        app.state.paper.halt()
        svc = app.state.learning
        champions = {league: svc.registry.current(league) for league in ["NFL", "NBA"]}
        evidence.update(
            restored=restored,
            champions_before=champions,
            isolated_evidence_directory=str(directory),
            research_new_game_threshold_override={"NFL": 1, "NBA": 1},
            paper_thresholds_unchanged=True,
        )
        started = time.monotonic()
        last_pulse = -10
        manual_requested = False
        newly_seen = {}
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client,
        ):
            while True:
                await asyncio.sleep(2)
                state = (await client.get("/api/learning")).json()
                bot = (await client.get("/api/bot")).json()
                scanner = (await client.get("/api/scanner")).json()
                elapsed = time.monotonic() - started
                for cp in state["checkpoints"]:
                    newly_seen[cp["league"]] = max(newly_seen.get(cp["league"], 0), cp["new_games"])
                assert bot["account_halted"] and not bot["enabled"] and not bot["live_enabled"]
                assert not state["automatic_promotion"] and state["successful_promotions"] == 0
                assert {league: svc.registry.current(league) for league in ["NFL", "NBA"]} == champions, (
                    "Research replaced champion without approval"
                )
                if elapsed - last_pulse >= 10:
                    print(
                        json.dumps(
                            {
                                "seconds": round(elapsed, 1),
                                "cycles": scanner["completed_cycles"],
                                "jobs": state["job_totals"],
                                "shadow_snapshots": state["shadow_observations"],
                            }
                        ),
                        flush=True,
                    )
                    last_pulse = elapsed
                # If the authorized source has no genuinely new results today,
                # exercise one explicit bounded queue request, recording that fact.
                if (
                    elapsed > 25
                    and len(state["checkpoints"]) == 2
                    and state["last_collection"] is not None
                    and state["next_evaluation"] is not None
                    and not state["jobs"]
                    and not manual_requested
                ):
                    response = await client.post(
                        "/api/learning/train/NBA",
                        headers={"Authorization": "Bearer " + isolated.control_token},
                    )
                    assert response.status_code == 200, "Manual fallback queue request failed"
                    manual_requested = True
                if (
                    elapsed >= seconds
                    and scanner["completed_cycles"] >= 3
                    and state["job_totals"]["completed"] >= 1
                    and state["job_totals"]["running"] == 0
                    and state["job_totals"]["queued"] == 0
                ):
                    break
                assert elapsed < max(300, seconds + 180), "Bounded learning/market validation did not finish"
            with sessions() as s:
                models = list(s.scalars(select(ModelEntry).where(ModelEntry.job_id.is_not(None))))
                jobs = list(s.scalars(select(LearningJob)))
            assert models and all(json.loads(m.metadata_json)["reproducibility"]["passed"] for m in models)
            assert all(json.loads(m.metadata_json)["safety_checks"]["passed"] for m in models), (
                "Existing paper-safety subset failed in offline trainer"
            )
            assert not app.state.paper.history()
            evidence.update(
                dwell_seconds=round(elapsed, 1),
                completed_cycles=scanner["completed_cycles"],
                newly_completed_games_seen=newly_seen,
                scheduled_retraining_exercised=not manual_requested,
                manual_queue_fallback_used=manual_requested,
                new_models=len(models),
                model_results=[
                    {
                        "version": m.version,
                        "league": m.league,
                        "status": m.status,
                        "scores": {
                            k: json.loads(m.metadata_json)["pooled_metrics"][k]
                            for k in ["games", "accuracy", "brier", "log_loss", "expected_calibration_error"]
                        },
                        "reproducible": json.loads(m.metadata_json)["reproducibility"]["passed"],
                        "paper_safety_passed": json.loads(m.metadata_json)["safety_checks"]["passed"],
                    }
                    for m in models
                ],
                jobs=[
                    {
                        "id": j.id,
                        "league": j.league,
                        "status": j.status,
                        "attempts": j.attempts,
                        "error": j.error,
                    }
                    for j in jobs
                ],
                shadow_snapshots=state["shadow_observations"],
                verified_forward_recommendations=state["verified_forward_recommendations"],
                actual_promotions=0,
                simulated_trades=0,
                original_champions_unchanged=True,
                provider_checks=[
                    {k: f.get(k) for k in ["source", "status", "error"]} for f in state["providers"]["feeds"]
                ],
                research_error=state["error"],
                historical_executable_roi=None,
            )
        isolated.background_workers_enabled = False
        restarted = create_app(isolated)
        async with restarted.router.lifespan_context(restarted):
            assert (
                restarted.state.paper.portfolio()["halted"]
                and not restarted.state.controller.status()["enabled"]
            )
            status = restarted.state.learning.status()
            assert {
                league: restarted.state.learning.registry.current(league) for league in ["NFL", "NBA"]
            } == champions
            assert status["shadow_observations"] == state["shadow_observations"]
            assert status["job_totals"]["completed"] == state["job_totals"]["completed"]
            evidence["restart_preserved_models_jobs_shadows_and_halt"] = True
    finally:
        evidence["retained_after"] = financial_state(source)
        evidence["retained_financial_records_unchanged"] = evidence["retained_after"] == before
        engine.dispose()
        source.dispose()
    assert evidence["retained_financial_records_unchanged"], "Original financial records changed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, required=True, help="New private isolated directory, must not exist"
    )
    parser.add_argument("--seconds", type=int, default=95)
    parser.add_argument("--bundle", type=Path, default=Path("research/phase5-models.tar.gz"))
    parser.add_argument(
        "--sha256", default="0507f39982d70b35d1f146258f48f256ecedbac98124f8590651151bbbc8c004"
    )
    parser.add_argument("--output", type=Path, default=Path("research/phase6-smoke.json"))
    args = parser.parse_args()
    if args.seconds < 60:
        parser.error("At least 60 seconds required")
    args.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    evidence = {
        "started_at": utcnow().isoformat(),
        "live_enabled": False,
        "profitability_supported": False,
        "scope": "Short genuine public-data training and read-only Kalshi validation. Isolated halted paper account; no model approval. Not multiweek or profitability evidence.",
    }
    try:
        asyncio.run(
            exercise(
                Settings(),
                args.directory.resolve(),
                args.seconds,
                args.bundle.resolve(),
                args.sha256,
                evidence,
            )
        )
        evidence["status"] = "passed"
    except Exception as exc:
        evidence.update(
            status="failed",
            error_type=type(exc).__name__,
            message=str(exc)
            if isinstance(exc, AssertionError)
            else "Bounded isolated validation failed; inspect sanitized job/worker history",
        )
    evidence["finished_at"] = utcnow().isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, default=str) + "\n")
    print(json.dumps(evidence, default=str), flush=True)
    if evidence["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
