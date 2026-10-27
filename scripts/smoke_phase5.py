"""Real read-only quotes and restored predictions; isolated halted paper account only."""

import argparse
import asyncio
import hashlib
import json
import secrets
import shutil
import tempfile
import time
from pathlib import Path

import httpx
from app.config import Settings
from app.database import Account, FeedRun, ResearchDecision, RiskPolicy, SportsRecord, Trade, make_database
from app.domain import utcnow
from app.main import create_app
from app.ml.models import load_model
from sqlalchemy import create_engine, insert, select


def financial_state(engine):
    with engine.connect() as c:
        records = {
            model.__tablename__: [
                dict(r) for r in c.execute(select(model.__table__).order_by(model.__table__.c[0])).mappings()
            ]
            for model in [Account, Trade, RiskPolicy]
        }
    return {
        "sha256": hashlib.sha256(json.dumps(records, sort_keys=True, default=str).encode()).hexdigest(),
        "halted": records[Account.__tablename__][0]["halted"],
        "trades": len(records[Trade.__tablename__]),
    }


async def exercise(cfg, directory, seconds, models, evidence):
    source = create_engine(cfg.database_url)
    evidence["retained_financial_state_before"] = financial_state(source)
    db_url = "sqlite:///" + str(directory / "isolated.db")
    engine, sessions = make_database(db_url)
    try:
        with source.connect() as c, engine.begin() as target:
            for model in [SportsRecord, FeedRun]:
                rows = [dict(r) for r in c.execute(select(model.__table__)).mappings()]
                if rows:
                    target.execute(insert(model), rows)
        research = directory / "research"
        shutil.copytree(models, research / "models")
        loaded = {
            league: load_model(research / "models", league)[1]["model_version"] for league in ["NFL", "NBA"]
        }
        isolated = Settings(
            _env_file=None,
            database_url=db_url,
            research_directory=str(research),
            control_token=secrets.token_urlsafe(32),
            scan_interval_seconds=30,
            book_snapshots_per_cycle=4,
            scan_series=["KXNFLGAME", "KXNBAGAME"],
            kalshi_requests_per_second=2,
            odds_api_key=cfg.odds_api_key,
            sportsdataio_api_key=cfg.sportsdataio_api_key,
            sportsdataio_production_access=cfg.sportsdataio_production_access,
        )
        app = create_app(isolated)
        # This is a NEW isolated account. Never change the retained account or clear its halt.
        app.state.paper.halt()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client,
        ):
            started = time.monotonic()
            last_pulse = -10
            while True:
                await asyncio.sleep(2)
                bot = (await client.get("/api/bot")).json()
                scanner = (await client.get("/api/scanner")).json()
                assert (
                    bot["worker_alive"]
                    and bot["account_halted"]
                    and not bot["enabled"]
                    and not bot["live_enabled"]
                )
                elapsed = time.monotonic() - started
                if elapsed - last_pulse >= 10:
                    print(
                        json.dumps(
                            {
                                "seconds": round(elapsed, 1),
                                "cycles": scanner["completed_cycles"],
                                "paper_halted": True,
                            }
                        ),
                        flush=True,
                    )
                    last_pulse = elapsed
                if elapsed >= seconds and scanner["completed_cycles"] >= 2:
                    break
                assert elapsed < max(180, seconds + 90), "Actual read-only scan did not complete two cycles"
            response = await client.get("/api/research/observation?days=7")
            assert response.status_code == 200, "Observation reporting failed"
            report = response.json()
            with sessions() as s:
                rows = list(s.scalars(select(ResearchDecision)))
                decisions = [json.loads(r.payload) for r in rows]
            assert rows and {r.league for r in rows} == {"NFL", "NBA"}, (
                "Both leagues require genuine model/quote observations"
            )
            assert all(
                p["market"]["quote_source"] == "kalshi-public-rest" and p["market"]["fee_document_sha256"]
                for p in decisions
            )
            predictions = [
                p
                for p in decisions
                if p["forecast"]["basis"] == "independent-sports" and p["model_probability"] is not None
            ]
            assert {p["market"]["league"] for p in predictions} == {"NFL", "NBA"}, (
                "Both restored models must produce genuine independent forecasts"
            )
            assert all(p["forecast"]["model_version"] == loaded[p["market"]["league"]] for p in predictions)
            assert not app.state.paper.history() and not report["profitability_supported"]
            evidence.update(
                dwell_seconds=round(elapsed, 1),
                completed_cycles=scanner["completed_cycles"],
                model_versions=loaded,
                independent_forecasts=len(predictions),
                unique_canonical_games=len({r.game_id for r in rows if r.game_id}),
                forecast_count_definition="Side/market snapshots; repeated teams, games and complementary contracts are not statistically independent samples",
                decisions=report["decisions"],
                actual_books=report["books"],
                model_match_examples=[
                    {
                        k: p[k]
                        for k in [
                            "game_id",
                            "outcome_team",
                            "model_probability",
                            "conservative_probability",
                            "price",
                            "reasons",
                        ]
                    }
                    | {"ticker": p["market"]["ticker"], "league": p["market"]["league"]}
                    for p in predictions[:8]
                ],
                probability_counts=report["recorded_probability_counts"],
                conservative_95=report["conservative_95_decisions"],
                net_roi_2_percent=report["net_roi_2_percent_decisions"],
                all_gates=report["all_gates_decisions"],
                rejection_categories=report["rejection_categories"],
                simulated_trades=0,
                bot_enabled=False,
                isolated_halt_preserved=True,
                historical_roi=report["historical_roi"],
                coverage=report["coverage_note"],
                providers=report["providers"]["feeds"][:8],
            )
        # Fresh process lifecycle over the SAME scratch database must retain records and OFF/halt state.
        isolated.background_workers_enabled = False
        restarted = create_app(isolated)
        async with restarted.router.lifespan_context(restarted):
            assert not restarted.state.controller.status()["enabled"]
            assert restarted.state.paper.portfolio()["halted"]
            with sessions() as s:
                assert len(list(s.scalars(select(ResearchDecision)))) == len(rows)
        evidence["restart_observations_persisted"] = True
    finally:
        evidence["retained_financial_state_after"] = financial_state(source)
        evidence["retained_financial_records_unchanged"] = (
            evidence["retained_financial_state_before"] == evidence["retained_financial_state_after"]
        )
        engine.dispose()
        source.dispose()
    assert evidence["retained_financial_records_unchanged"], "Retained financial records changed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=65)
    parser.add_argument("--models", type=Path, required=True, help="Trusted clean restored model directory")
    parser.add_argument(
        "--retain-directory",
        type=Path,
        help="New isolated directory for durable forward evidence; must not exist",
    )
    parser.add_argument("--output", type=Path, default=Path("research/phase5-smoke.json"))
    args = parser.parse_args()
    if args.seconds < 60:
        parser.error("At least 60 seconds required")
    evidence = {
        "started_at": utcnow().isoformat(),
        "live_enabled": False,
        "profitability_supported": False,
        "scope": "Bounded real read-only Kalshi scan, restored models and isolated halted paper account. Not a multiweek or profitability test.",
    }
    try:
        if args.retain_directory:
            args.retain_directory.mkdir(parents=True, exist_ok=False)
            evidence["isolated_evidence_directory"] = str(args.retain_directory.resolve())
            asyncio.run(
                exercise(Settings(), args.retain_directory.resolve(), args.seconds, args.models, evidence)
            )
        else:
            with tempfile.TemporaryDirectory(prefix="kalshi-phase5-") as folder:
                asyncio.run(exercise(Settings(), Path(folder), args.seconds, args.models, evidence))
        evidence["status"] = "passed"
    except Exception as exc:
        evidence.update(
            status="failed",
            error_type=type(exc).__name__,
            message=str(exc)
            if isinstance(exc, AssertionError)
            else "Read-only smoke failed; inspect sanitized worker diagnostics",
        )
    evidence["finished_at"] = utcnow().isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, default=str) + "\n")
    print(json.dumps(evidence, default=str), flush=True)
    if evidence["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
