"""Check actual schedules/model outputs and an authenticated local Kalshi scan; no orders."""

import json

import httpx
from app.config import Settings
from app.database import make_database
from app.domain import utcnow
from app.ml.service import ForecastService
from app.sports.store import SportsStore


def main():
    settings = Settings()
    engine, sessions = make_database(settings.database_url)
    service = ForecastService(settings, SportsStore(sessions))
    try:
        for league in ["NFL", "NBA"]:
            game = min(
                (g for g in service.games[league] if g.status == "scheduled" and g.starts_at > utcnow()),
                key=lambda g: g.starts_at,
            )
            forecast = service.for_game(game, game.home_team)
            assert forecast.basis == "independent-sports" and forecast.calibrated_probability is not None
            print(
                json.dumps(
                    {
                        "league": league,
                        "actual_published_game": game.game_id,
                        "raw": str(forecast.raw_probability),
                        "calibrated": str(forecast.calibrated_probability),
                        "conservative": str(forecast.conservative_probability),
                        "data_quality": forecast.data_quality,
                        "provisional": forecast.provisional,
                        "model": forecast.model_version,
                    }
                )
            )
        with httpx.Client(timeout=120) as client:
            root = "http://127.0.0.1:8000"
            client.get(root + "/api/health").raise_for_status()
            refresh = client.post(
                root + "/api/scanner/refresh", headers={"Authorization": "Bearer " + settings.control_token}
            )
            refresh.raise_for_status()
            state = refresh.json()
            rows = client.get(root + "/api/markets", params={"search": "KXNFLGAME", "limit": 200}).json()[
                "items"
            ]
            independent = [row for row in rows if row["forecast"]["basis"] == "independent-sports"]
            assert independent and state["automatic_paper_trades"] == 0
            assert all(row["recommended_quantity"] == 0 for row in rows)
            assert client.get(root + "/api/health").json()["live_enabled"] is False
            print(
                "Actual local scan:",
                state["count"],
                "markets;",
                len(independent),
                "independent NFL rows in inspected page; zero automatic trades; live disabled",
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
