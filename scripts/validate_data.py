"""Read-only real provider/matching checks. Never creates paper or live orders."""

import argparse
import asyncio
import json
from pathlib import Path

from app.config import Settings
from app.database import make_database
from app.domain import utcnow
from app.kalshi import KalshiClient
from app.ml.service import ForecastService, winner_rules_verified
from app.sports.consensus import sportsbook_consensus
from app.sports.service import SportsService
from fastapi.encoders import jsonable_encoder


async def validate():
    settings = Settings()
    engine, sessions = make_database(settings.database_url)
    sports = SportsService(settings, sessions)
    client = KalshiClient(settings.kalshi_base_url, requests_per_second=settings.kalshi_requests_per_second)
    try:
        feeds = await sports.refresh(include_history=False)
        forecasting = ForecastService(settings, sports.store)
        result = {
            "observed_at": utcnow().isoformat(),
            "mode": "paper",
            "live_enabled": False,
            "orders_submitted": 0,
            "credential_presence": {
                "sportsdataio": bool(settings.sportsdataio_api_key),
                "odds_api": bool(settings.odds_api_key),
            },
            "sportsdataio_production_access": settings.sportsdataio_production_access,
            "licensed_feeds": feeds,
            "leagues": {},
            "quote_checks": [],
        }
        for league in ["NFL", "NBA"]:
            games = sports.store.records("game", league)
            odds = sports.store.records("odds", league)
            matched = [(g, sportsbook_consensus(g, odds)) for g in games if g.status == "scheduled"]
            matched = [(g, r) for g, r in matched if r["groups"]]
            matched.sort(key=lambda item: item[0].starts_at)
            result["leagues"][league] = {
                "games": len(games),
                "team_statistics": len(sports.store.records("stats", league)),
                "injury_records": len(sports.store.records("injury", league)),
                "stored_odds_quotes": len(odds),
                "matched_schedule_events": len(matched),
                "sufficient_consensus_events": sum(r["available"] for _, r in matched),
                "example_consensus": {"game_id": matched[0][0].game_id, **matched[0][1]} if matched else None,
            }
        markets = await client.scan(settings.scan_series)
        result["kalshi_scanned_markets"] = len(markets)
        mapped, verified = 0, 0
        for m in markets:
            g = forecasting.enrich(m)
            mapped += bool(g)
            verified += bool(g and m.outcome_team and winner_rules_verified(m, g))
        result["schedule_mapped_markets"] = mapped
        result["verified_winner_rules"] = verified
        for league in ["NFL", "NBA"]:
            for m in markets:
                g = forecasting.match(m)
                if m.league != league or not g or not m.outcome_team or not winner_rules_verified(m, g):
                    continue
                current = await client.executable_market(m.ticker)
                forecast = forecasting.forecast(current)
                assert current.yes_bid is None or current.no_ask == 1 - current.yes_bid
                assert current.no_bid is None or current.yes_ask == 1 - current.no_bid
                assert (
                    current.rules_verified and current.market_type == "binary" and current.notional_value == 1
                )
                result["quote_checks"].append({"market": current, "forecast": forecast})
                break
        if len(result["quote_checks"]) != 2 or any(
            not result["leagues"][league]["games"] for league in ["NFL", "NBA"]
        ):
            raise RuntimeError("Required public sports/matching/book checks did not complete")
        return result
    finally:
        await client.close()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = asyncio.run(validate())
    content = json.dumps(jsonable_encoder(result), indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n")
    print(content)


if __name__ == "__main__":
    main()
