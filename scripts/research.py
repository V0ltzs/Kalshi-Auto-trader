"""Refresh timestamped research feeds and train independent paper-only league models."""

import argparse
import asyncio
import json

from app.config import Settings
from app.database import make_database
from app.ml.service import ForecastService
from app.sports.service import SportsService
from fastapi.encoders import jsonable_encoder


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["ingest", "train", "status"])
    parser.add_argument("--league", choices=["NFL", "NBA", "all"], default="all")
    args = parser.parse_args()
    settings = Settings()
    engine, sessions = make_database(settings.database_url)
    sports = SportsService(settings, sessions)
    try:
        if args.action == "ingest":
            result = asyncio.run(sports.refresh())
        else:
            forecasts = ForecastService(settings, sports.store)
            if args.action == "train":
                result = {
                    league: forecasts.train(league)
                    for league in (["NFL", "NBA"] if args.league == "all" else [args.league])
                }
            else:
                result = {"data": sports.store.status(), "forecasting": forecasts.status()}
        print(json.dumps(jsonable_encoder(result), indent=2))
        if args.action == "ingest" and any(
            result.get("public-history-" + league, {}).get("status") != "ok" for league in ("NFL", "NBA")
        ):
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
