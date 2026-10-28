"""Collect actual public price history or replay externally supplied audited books."""

import argparse
import asyncio
import json
from pathlib import Path

from app.config import Settings
from app.database import make_database
from app.fee_verification import FeeVerifier
from app.kalshi import KalshiClient
from app.ml.service import ForecastService
from app.research.archive import EvidenceArchive
from app.research.dataset import export_recorded
from app.research.history import collect_history
from app.research.replay import ReplayDataset, replay
from app.sports.store import SportsStore
from fastapi.encoders import jsonable_encoder


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    collect = commands.add_parser("collect")
    collect.add_argument("--ticker", required=True)
    collect.add_argument("--hours", type=int, default=24)
    record = commands.add_parser("record")
    record.add_argument("--ticker", action="append", required=True)
    export = commands.add_parser("export")
    export.add_argument("--ticker", action="append", required=True)
    export.add_argument("--side", choices=["yes", "no"], default="yes")
    run = commands.add_parser("replay")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--latency-ms", type=int, default=1000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = Settings()
    if args.action in {"collect", "record", "export"}:

        async def collect_actual():
            client = KalshiClient(
                settings.kalshi_base_url,
                requests_per_second=settings.kalshi_requests_per_second,
                fee_verifier=FeeVerifier(),
            )
            try:
                archive = EvidenceArchive(settings.research_directory)
                if args.action == "collect":
                    return await collect_history(client, archive, args.ticker, args.hours)
                if args.action == "export":
                    return (await export_recorded(client, archive, args.ticker, args.side)).model_dump(
                        mode="json"
                    )
                engine, sessions = make_database(settings.database_url)
                try:
                    forecaster = ForecastService(settings, SportsStore(sessions))
                    records = []
                    for ticker in args.ticker:
                        market = await client.executable_market(ticker)
                        forecast = forecaster.forecast(market)
                        if not market.rules_verified:
                            raise ValueError("Unverified winner mapping; no recorded decision")
                        records.append({"market": market, "forecast": forecast})
                    return {
                        "mode": "paper",
                        "live_enabled": False,
                        "orders_submitted": 0,
                        "recorded": records,
                    }
                finally:
                    engine.dispose()
            finally:
                await client.close()

        result = asyncio.run(collect_actual())
    else:
        dataset = ReplayDataset.model_validate_json(args.input.read_text())
        result = replay(
            dataset, latency_ms=args.latency_ms, archive=EvidenceArchive(settings.research_directory)
        )
    content = json.dumps(jsonable_encoder(result), indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n")
    print(content)


if __name__ == "__main__":
    main()
