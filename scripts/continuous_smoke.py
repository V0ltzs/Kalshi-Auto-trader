"""Real public data, isolated ledger, no browser or live API. Faults are explicitly injected."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from app.config import Settings
from app.domain import utcnow
from app.main import create_app


def development_state(path):
    if not path:
        return None
    # No SQLAlchemy initialization, migrations, resume, or write on the development account.
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as connection:
        row = connection.execute("SELECT halted, cash, reserve FROM paper_account WHERE id=1").fetchone()
    return list(row)


async def run(args):
    before = development_state(args.development_db)
    result = {
        "started_at": utcnow().isoformat(),
        "source": "real Kalshi read-only production API",
        "fault_injection": "One synthetic transport failure between real scans",
        "browser_open": False,
        "live_enabled": False,
        "development_before": before,
    }
    with tempfile.TemporaryDirectory(prefix="phase4-smoke-", dir="work") as directory:
        settings = Settings(
            database_url="sqlite:///" + str(Path(directory).resolve() / "paper.db"),
            research_directory=str(Path(directory).resolve() / "research"),
            control_token="isolated-smoke-token-not-a-credential",
            scan_interval_seconds=30,
            scan_series=["KXNFLGAME", "KXNBAGAME"],
            book_samples_per_league=1,
            worker_autostart=False,
        )
        app = create_app(settings)
        scanner, paper, control = app.state.scanner, app.state.paper, app.state.control
        # This smoke exercises public market operation. Licensed sports/model integrations
        # require separate credentials and are not claimed as available in this isolated ledger.
        scanner.sports = None
        result["model_limitation"] = "Fresh isolated research store has no validated independent models"
        async with app.router.lifespan_context(app):
            control.change(True)
            scanner.start()
            async with asyncio.timeout(args.timeout):
                while scanner.scans < 1:
                    if scanner.error:
                        raise RuntimeError(scanner.error)
                    await asyncio.sleep(0.5)
                first = scanner.scans
                result["first_scan"] = {"count": len(scanner.markets), "at": scanner.last_success.isoformat()}
                print("First real background scan succeeded", flush=True)
                original = scanner.client.scan
                injected = False

                async def temporary_failure(*scan_args, **scan_kwargs):
                    nonlocal injected
                    if not injected:
                        injected = True
                        raise RuntimeError("INJECTED temporary API failure; not a provider outage")
                    return await original(*scan_args, **scan_kwargs)

                scanner.client.scan = temporary_failure
                while not injected or scanner.scans <= first:
                    await asyncio.sleep(0.5)
                result["failure_recovered"] = scanner.error is None and paper.portfolio()["halted"]
                result["scan_count"] = scanner.scans
                result["last_success"] = scanner.last_success.isoformat()
                print("Injected failure recovered; emergency/risk halt preserved", flush=True)
                control.change(False)
                count = len(paper.history())
                await scanner.refresh()
                result["stop_prevents_new_orders"] = len(paper.history()) == count
                result["trades"] = len(paper.history())
                result["book_records"] = len(
                    list((Path(directory) / "research/execution/books").glob("*.json"))
                )
                result["books_digest"] = hashlib.sha256(
                    "".join(
                        sorted(p.stem for p in (Path(directory) / "research/execution/books").glob("*.json"))
                    ).encode()
                ).hexdigest()
        restarted = create_app(settings)
        async with restarted.router.lifespan_context(restarted):
            result["restart_off"] = not restarted.state.control.status()["enabled"]
            result["isolated_halt_preserved"] = restarted.state.paper.portfolio()["halted"]
    after = development_state(args.development_db)
    result["development_after"] = after
    result["development_unchanged"] = before == after
    result["finished_at"] = utcnow().isoformat()
    result["passed"] = all(
        result[k]
        for k in [
            "failure_recovered",
            "stop_prevents_new_orders",
            "restart_off",
            "isolated_halt_preserved",
            "development_unchanged",
        ]
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="docs/reports/phase4_continuous_smoke.json")
    parser.add_argument("--development-db")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args))
    except Exception as error:
        result = {
            "passed": False,
            "error": f"{type(error).__name__}: {str(error)[:300]}",
            "source": "real Kalshi public API; no fabricated substitute",
            "live_enabled": False,
        }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
