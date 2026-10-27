"""Read-only Kalshi dwell test in a temporary paper account; retained halt untouched."""

import argparse
import asyncio
import json
import secrets
import shutil
import tempfile
import time
from pathlib import Path

import httpx
from app.config import Settings
from app.database import (
    Account,
    FeedRun,
    MarketObservation,
    PaperAttempt,
    PerformancePoint,
    SportsRecord,
    Trade,
    make_database,
)
from app.domain import utcnow
from app.main import create_app
from sqlalchemy import create_engine, func, insert, select


def retained_state(engine):
    with engine.connect() as c:
        row = c.execute(select(Account.cash, Account.allocation, Account.reserve, Account.halted)).first()
        return {
            "account": [str(v) for v in row] if row else None,
            "trades": c.scalar(select(func.count()).select_from(Trade)),
        }


async def exercise(source, directory, seconds, evidence):
    db_url = "sqlite:///" + str(directory / "isolated-paper.db")
    original = create_engine(source.database_url)
    evidence["retained_account_before"] = retained_state(original)
    engine, sessions = make_database(db_url)
    try:
        with original.connect() as c, engine.begin() as target:
            for model in [SportsRecord, FeedRun]:
                rows = [dict(r) for r in c.execute(select(model.__table__)).mappings()]
                if rows:
                    target.execute(insert(model), rows)
        root = directory / "research"
        models = Path(source.research_directory) / "models"
        if models.exists():
            shutil.copytree(models, root / "models")
        cfg = Settings(
            _env_file=None,
            database_url=db_url,
            research_directory=str(root),
            control_token=secrets.token_urlsafe(32),
            paper_initial_cash=source.paper_initial_cash,
            scan_interval_seconds=30,
            book_snapshots_per_cycle=2,
            kalshi_requests_per_second=1,
            sportsdataio_api_key=source.sportsdataio_api_key,
            odds_api_key=source.odds_api_key,
            sportsdataio_production_access=source.sportsdataio_production_access,
        )
        auth = {"Authorization": "Bearer " + cfg.control_token}
        app = create_app(cfg)
        pulses, first_heartbeat, last_heartbeat = [], None, None
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://paper-smoke"
            ) as client,
        ):
            evidence["phase"] = "startup_and_start"
            initial = (await client.get("/api/bot")).json()
            assert not initial["enabled"] and not initial["account_halted"], "Scratch startup must be OFF"
            assert (await client.post("/api/bot", json={"enabled": True})).status_code == 401, (
                "Unauthenticated START must fail"
            )
            start = await client.post("/api/bot", json={"enabled": True}, headers=auth)
            assert start.status_code == 200 and start.json()["enabled"], "Authenticated scratch START failed"
            begin = time.monotonic()
            evidence["phase"] = "continuous_read_only_operation"
            while True:
                await asyncio.sleep(2)
                bot = (await client.get("/api/bot")).json()
                scan = (await client.get("/api/scanner")).json()
                first_heartbeat = first_heartbeat or bot["heartbeat"]
                last_heartbeat = bot["heartbeat"]
                assert bot["worker_alive"] and not bot["live_enabled"], (
                    "Worker disconnected or paper-only invariant failed"
                )
                assert not bot["account_halted"], "Scratch risk halt occurred; never automatically reset"
                elapsed = time.monotonic() - begin
                if not pulses or elapsed - pulses[-1]["seconds"] >= 10:
                    pulse = {
                        "seconds": round(elapsed, 1),
                        "cycles": scan["completed_cycles"],
                        "worker_alive": bot["worker_alive"],
                        "enabled": bot["enabled"],
                    }
                    pulses.append(pulse)
                    print(json.dumps({"progress": pulse}), flush=True)
                if elapsed >= seconds and scan["completed_cycles"] >= 2:
                    break
                assert elapsed < max(180, seconds + 90), "Two actual scan cycles did not complete"
            assert first_heartbeat != last_heartbeat, "Heartbeat did not advance"
            evidence["phase"] = "stop_and_recording"
            off = await client.post("/api/bot", json={"enabled": False}, headers=auth)
            assert (
                off.status_code == 200 and not off.json()["enabled"] and off.json()["pending_orders"] == 0
            ), "STOP did not revoke paper authority"
            performance = (await client.get("/api/performance")).json()
            research = (await client.get("/api/research")).json()
            with sessions() as s:
                books = [json.loads(r.payload) for r in s.scalars(select(MarketObservation))]
                points = s.scalar(select(func.count()).select_from(PerformancePoint))
            assert books and {r["league"] for r in books} == {"NFL", "NBA"}, (
                "Both leagues need actual recorded books"
            )
            assert all(
                r["quote_source"] == "kalshi-public-rest"
                and r["fee_document_verified_at"]
                and r["fee_document_sha256"]
                for r in books
            ), "Recorded current fee proof missing"
            assert not performance["live_enabled"] and not performance["profitability_supported"], (
                "Paper or evidence invariant failed"
            )
            evidence.update(
                dwell_seconds=round(elapsed, 1),
                completed_cycles=scan["completed_cycles"],
                heartbeat_advanced=True,
                actual_book_observations=len(books),
                leagues=sorted({r["league"] for r in books}),
                verified_winner_rules_observations=sum(r["rules_verified"] for r in books),
                fee_document_sha256=sorted({r["fee_document_sha256"] for r in books}),
                equity_observations=points,
                simulated_trades=performance["trades"],
                automatic_trades=performance["automatic_trades"],
                simulated_total_profit=performance["total_profit"],
                pulses=pulses,
                model_versions={k: v["model_version"] for k, v in research["forecasting"]["models"].items()},
                data_counts=research["data"]["counts"],
                feeds=[
                    {k: f.get(k) for k in ["source", "status", "error"]}
                    for f in research["data"]["feeds"][:8]
                ],
            )
        evidence["phase"] = "restart"
        reboot_app = create_app(cfg)
        async with (
            reboot_app.router.lifespan_context(reboot_app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=reboot_app), base_url="http://paper-smoke"
            ) as client,
        ):
            reboot = (await client.get("/api/bot")).json()
            assert not reboot["enabled"] and not reboot["authorized"] and reboot["pending_orders"] == 0, (
                "Restart must remain OFF"
            )
            assert (await client.get("/api/performance")).json()["trades"] == performance["trades"], (
                "Restart changed holdings/history"
            )
        with sessions() as s:
            assert (
                s.scalar(
                    select(func.count()).select_from(PaperAttempt).where(PaperAttempt.status == "pending")
                )
                == 0
            ), "Pending requests survived shutdown"
        evidence.update(start_stop_verified=True, restart_defaults_off=True, pending_after_shutdown=0)
    finally:
        evidence["retained_account_after"] = retained_state(original)
        evidence["retained_state_unchanged"] = (
            evidence["retained_account_before"] == evidence["retained_account_after"]
        )
        engine.dispose()
        original.dispose()
    assert evidence["retained_state_unchanged"], "Retained account changed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=90)
    parser.add_argument("--output", type=Path, default=Path("research/phase4-smoke.json"))
    args = parser.parse_args()
    if args.seconds < 60:
        parser.error("At least 60 seconds of actual operation required")
    evidence = {
        "started_at": utcnow().isoformat(),
        "profitability_supported": False,
        "live_enabled": False,
        "scope": "Short real read-only Kalshi run; isolated temporary paper account, no browser. Not a 24-hour uptime or profitability test.",
    }
    try:
        with tempfile.TemporaryDirectory(prefix="kalshi-phase4-") as scratch:
            asyncio.run(exercise(Settings(), Path(scratch), args.seconds, evidence))
        evidence["status"] = "passed"
    except Exception as exc:
        evidence.update(
            status="failed",
            error_type=type(exc).__name__,
            message=str(exc)
            if isinstance(exc, AssertionError)
            else "Actual-data smoke failed; inspect sanitized worker health before retrying",
        )
    evidence["finished_at"] = utcnow().isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence), flush=True)
    if evidence["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
