"""Bounded genuine-data PostgreSQL/process interruption and restore, isolated paper only."""

import argparse
import asyncio
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
from app.config import Settings
from app.database import BotState, make_database
from app.domain import utcnow
from app.learning.registry import critical_code_sha256
from app.learning.schema import LearningState
from app.recovery import backup, copy_sqlite, fingerprints, restore
from smoke_phase5 import financial_state
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


def docker(action, container):
    if not re.fullmatch(r"kalshi-phase7-[a-zA-Z0-9_-]+", container):
        raise ValueError("Only an explicitly named Phase 7 isolated test container may be interrupted")
    env = dict(os.environ)
    for key in ["DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"]:
        env.pop(key, None)
    subprocess.run(
        ["docker", "--host=unix:///var/run/docker.sock", action, container],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )


def create_isolated_database(admin_url, label):
    name = "phase7_" + label + "_" + uuid.uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE template0')
    finally:
        admin.dispose()
    return make_url(admin_url).set(database=name).render_as_string(hide_password=False)


async def exercise(args, evidence):
    root_cfg = Settings()
    original = create_engine(root_cfg.database_url)
    before = financial_state(original)
    evidence["retained_before"] = before
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    admin_url = args.admin_url_file.read_text().strip()
    url = create_isolated_database(admin_url, "operational")
    research = directory / "research"
    copy_started = time.perf_counter()
    evidence["sqlite_to_postgres"] = copy_sqlite(args.source_db, args.source_research, url, research)
    evidence["copy_seconds"] = round(time.perf_counter() - copy_started, 3)
    engine, sessions = make_database(url)
    token = secrets.token_urlsafe(32)
    env = dict(os.environ)
    env.update(
        DATABASE_URL=url,
        RESEARCH_DIRECTORY=str(research),
        CONTROL_TOKEN=token,
        BACKGROUND_WORKERS_ENABLED="true",
        LEARNING_TRAINING_ENABLED="false",
        SCAN_SERIES='["KXNFLGAME","KXNBAGAME"]',
        SCAN_INTERVAL_SECONDS="30",
        BOOK_SNAPSHOTS_PER_CYCLE="2",
        WORKER_HEARTBEAT_SECONDS="2",
        WORKER_SUPERVISION_ENABLED="true",
        WORKER_SUPERVISION_SECONDS="2",
        WORKER_LEASE_SECONDS="20",
        MAINTENANCE_INTERVAL_SECONDS="5",
        LEARNING_POLL_SECONDS="2",
        LEARNING_DAILY_SECONDS="60",
        LEARNING_REVIEW_SECONDS="60",
    )
    process = None
    logfile = None
    down = False
    auth = {"Authorization": "Bearer " + token}
    base = f"http://127.0.0.1:{args.port}"
    log_path = directory / "backend-private.log"

    def launch():
        nonlocal process, logfile
        logfile = log_path.open("ab")
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(args.port),
                "--no-access-log",
            ],
            env=env,
            stdout=logfile,
            stderr=logfile,
        )

    async def stop():
        nonlocal process, logfile
        if process and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, 45)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait, 5)
                raise AssertionError("Backend did not shut down gracefully") from None
        if logfile:
            logfile.close()

    async def get(client, path):
        response = await client.get(base + path, timeout=15)
        response.raise_for_status()
        return response.json()

    async def wait_database(client, healthy=True):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                report = await get(client, "/api/operations")
                if report["database"]["healthy"] is healthy:
                    return report
            except (httpx.HTTPError, ValueError):
                pass
            await asyncio.sleep(2)
        raise AssertionError("Expected database health state did not appear within the bounded window")

    try:
        launch()
        # This loopback-only client does not alter the provider clients' inherited proxy/CA.
        async with httpx.AsyncClient(trust_env=False) as client:
            initial = await wait_database(client)
            assert initial["paper"]["account_halted"] and not initial["paper"]["enabled"]
            champions = {k: v["version"] for k, v in initial["models"].items()}
            assert all(v["ready"] for v in initial["models"].values())
            start = time.monotonic()
            while True:
                status = await get(client, "/api/scanner")
                report = await get(client, "/api/operations")
                elapsed = time.monotonic() - start
                print(
                    json.dumps(
                        {
                            "seconds": round(elapsed, 1),
                            "cycles": status["completed_cycles"],
                            "forward": report["forward"],
                            "research_alive": report["research"]["worker_alive"],
                        }
                    ),
                    flush=True,
                )
                assert (
                    report["paper"]["account_halted"]
                    and not report["paper"]["enabled"]
                    and not report["live_enabled"]
                )
                if elapsed >= args.seconds and status["completed_cycles"] >= 2:
                    break
                if elapsed > args.seconds + 90:
                    raise AssertionError("Real market scanning did not complete within the bounded window")
                await asyncio.sleep(10)
            evidence.update(
                real_data_seconds=round(elapsed, 1),
                scan_cycles=status["completed_cycles"],
                forward=report["forward"],
                providers=report["providers"],
                resources=report["resources"],
                scheduled_research=report["research"],
                champions=champions,
            )
            response = await client.post(base + "/api/bot", headers=auth, json={"enabled": True}, timeout=10)
            assert response.status_code == 409, "Halted account accepted START"
            assert (
                await client.post(base + "/api/bot", headers=auth, json={"enabled": False})
            ).status_code == 200
            assert (await client.post(base + "/api/emergency-stop", headers=auth)).status_code == 200
            evidence["stop_and_halted_start_protocol_verified"] = True
            await asyncio.to_thread(docker, "stop", args.interrupt_container)
            down = True
            failure = await wait_database(client, False)
            assert failure["status"] == "critical" and failure["paper"] is None
            await asyncio.sleep(3)
            await asyncio.to_thread(docker, "start", args.interrupt_container)
            down = False
            await asyncio.to_thread(process.wait, 45)
            assert process.returncode in [0, -signal.SIGTERM], (
                "Supervised recovery did not exit after SIGTERM"
            )
            with sessions() as s:
                assert not s.get(BotState, 1).owner and not s.get(LearningState, 1).owner, (
                    "Worker leases not released by graceful shutdown"
                )
            evidence["supervised_exit_after_persisting_halt"] = True
            evidence["actual_database_interruption_reconnection"] = True
            await stop()
            launch()
            restarted = await wait_database(client)
            assert restarted["paper"]["account_halted"] and not restarted["paper"]["enabled"]
            assert restarted["forward"]["predictions"] >= report["forward"]["predictions"]
            assert {k: v["version"] for k, v in restarted["models"].items()} == champions
            evidence["actual_backend_process_restart_preserved_predictions_models_off_and_halt"] = True
            evidence["post_restart_operations"] = restarted
            await stop()
        before_backup = fingerprints(engine)
        backup_result = backup(engine, research, directory / "backups")
        restored_url = create_isolated_database(admin_url, "restored")
        restored_root = directory / "restored-research"
        evidence["backup"] = {k: v for k, v in backup_result.items() if k != "directory"}
        evidence["restoration"] = restore(
            Path(backup_result["directory"]), backup_result["manifest_sha256"], restored_url, restored_root
        )
        target, _ = make_database(restored_url)
        try:
            restored_fin = fingerprints(target)
            for table in ["paper_account", "paper_trades", "risk_policy"]:
                assert before_backup[table] == restored_fin[table]
        finally:
            target.dispose()
        env.update(
            DATABASE_URL=restored_url,
            RESEARCH_DIRECTORY=str(restored_root),
            BACKGROUND_WORKERS_ENABLED="false",
        )
        launch()
        async with httpx.AsyncClient(trust_env=False) as client:
            restored_status = await wait_database(client)
            assert restored_status["paper"]["account_halted"] and not restored_status["paper"]["enabled"]
            assert all(v["ready"] for v in restored_status["models"].values())
            assert {k: v["version"] for k, v in restored_status["models"].items()} == champions
            evidence["restored_fresh_process_model_readiness"] = True
            evidence["restored_forward_counts"] = restored_status["forward"]
            evidence["comparisons"] = restored_status["comparisons"]
        await stop()
        # Persist only private URL selectors, never in committed evidence or logs.
        private = directory / "private-recovery-selectors.json"
        private.write_text(
            json.dumps(
                {
                    "source_url": url,
                    "restored_url": restored_url,
                    "backup_directory": backup_result["directory"],
                }
            )
        )
        private.chmod(0o600)
    finally:
        if down:
            await asyncio.to_thread(docker, "start", args.interrupt_container)
        await stop()
        evidence["retained_after"] = financial_state(original)
        evidence["retained_financial_records_unchanged"] = before == evidence["retained_after"]
        original.dispose()
        engine.dispose()
    assert evidence["retained_financial_records_unchanged"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--admin-url-file", type=Path, required=True)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--source-research", type=Path, required=True)
    parser.add_argument("--interrupt-container", required=True)
    parser.add_argument("--port", type=int, default=18707)
    parser.add_argument("--seconds", type=int, default=75)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seconds < 60:
        parser.error("At least 60 seconds of real-source observation required")
    evidence = {
        "started_at": utcnow().isoformat(),
        "code_sha256": critical_code_sha256(),
        "scope": "Bounded genuine-data, isolated PostgreSQL demonstration. No original-account writes, live orders, model promotion or fabricated outcomes. Not production deployment or multiweek evidence.",
        "live_enabled": False,
        "profitability_supported": False,
    }
    try:
        asyncio.run(exercise(args, evidence))
        evidence["status"] = "passed"
    except Exception as exc:
        evidence.update(
            status="failed",
            error_type=type(exc).__name__,
            message=str(exc)
            if isinstance(exc, AssertionError)
            else "Bounded operational check failed; inspect private logs and retained isolated state",
        )
    evidence["finished_at"] = utcnow().isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, default=str) + "\n")
    print(json.dumps({"status": evidence["status"], "finished_at": evidence["finished_at"]}), flush=True)
    if evidence["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
