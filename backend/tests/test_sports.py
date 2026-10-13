import json
from datetime import timedelta

import httpx
import pytest
from app.domain import utcnow
from app.kalshi import DataUnavailable
from app.sports.history import parse_nba, parse_nba_schedule, parse_nfl
from app.sports.providers import (
    SportsDataIO,
    TheOddsAPI,
    normalize_games,
    normalize_injuries,
    normalize_stats,
)
from app.sports.store import SportsStore


def test_nfl_dates_aliases_and_future_results():
    text = "season,gameday,gametime,home_team,away_team,home_score,away_score,location\n2025,2025-10-12,13:00,OAK,SD,17,20,Home\n2027,2027-11-15,20:15,DAL,PHI,0,0,Home\n"
    games = parse_nfl(text)
    assert games[0].home_team == "LV" and games[0].away_team == "LAC"
    assert games[0].starts_at.hour == 17  # DST honored.
    assert games[0].status == "final" and games[0].result_available_at > games[0].starts_at
    assert games[1].status == "scheduled" and games[1].home_score is None


def test_nba_no_upstream_elo_or_forecast_features():
    text = "lg_id,game_location,_iscopy,date_game,team_id,opp_id,year_id,pts,opp_pts,elo_i,forecast\nNBA,H,0,1/2/2025,NYK,BOS,2025,101,99,9999,0.999\nNBA,A,1,1/2/2025,BOS,NYK,2025,99,101,0,0.001\n"
    games = parse_nba(text)
    assert len(games) == 1 and games[0].home_score == 101
    assert "elo" not in games[0].model_dump_json() and "forecast" not in games[0].model_dump_json()


def test_archive_ignores_unknown_teams_preseason_and_future_zero_scores():
    now = utcnow()
    row = {
        "season_type": 2,
        "season": 2027,
        "game_date": (now + timedelta(days=10)).date(),
        "game_date_time": now + timedelta(days=10),
        "home_abbreviation": "SA",
        "away_abbreviation": "NY",
        "home_score": 0,
        "away_score": 0,
        "status_type_completed": False,
    }
    games = parse_nba_schedule([row])
    assert games[0].home_team == "SAS" and games[0].away_team == "NYK" and games[0].home_score is None
    assert parse_nba_schedule([{**row, "home_abbreviation": "TBD", "away_abbreviation": "TBD"}]) == []
    assert parse_nba_schedule([{**row, "season_type": 1}]) == []


def test_provider_stats_and_injury_completeness():
    stats = normalize_stats(
        "NBA", 2026, [{"Team": "BOS", "Games": 2, "Points": 220, "OpponentPoints": 200, "Possessions": 200}]
    )
    assert stats[0].metrics["net_rating"] == 10
    with pytest.raises(DataUnavailable):
        normalize_injuries("NBA", [{"Team": "BOS", "PlayerID": 1}])
    injuries = normalize_injuries(
        "NBA",
        [{"Team": "BOS", "PlayerID": 1, "FirstName": "Test", "LastName": "Player", "InjuryStatus": None}],
    )
    assert injuries[0].status == "Unknown"  # Blank coverage is not evidence of health.
    with pytest.raises(DataUnavailable):
        normalize_injuries(
            "NBA", [{"Team": "BOS", "PlayerID": 1, "InjuryStatus": "Healthy", "IsScrambled": True}]
        )
    with pytest.raises(DataUnavailable):
        normalize_stats("NFL", 2026, [{"Team": "DAL", "IsScrambled": True}])
    with pytest.raises(DataUnavailable):
        normalize_stats("NFL", 2026, [{"Team": "DAL", "PassingYards": float("inf")}])


async def test_missing_credentials_and_trial_data_do_not_make_requests():
    def forbidden(request):
        raise AssertionError("A missing/unlicensed key must not be used")

    for key, production in [("", True), ("fixture-key", False)]:
        client = SportsDataIO(key, production, httpx.MockTransport(forbidden))
        try:
            with pytest.raises(DataUnavailable):
                await client.fetch("NFL", 2026)
        finally:
            await client.close()
    odds = TheOddsAPI("", httpx.MockTransport(forbidden))
    try:
        with pytest.raises(DataUnavailable):
            await odds.fetch("NBA")
    finally:
        await odds.close()


async def test_sportsdataio_production_contract_and_scramble_guard():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        assert request.headers["Ocp-Apim-Subscription-Key"] == "fixture-only-secret"
        if "ScoresBySeason" in request.url.path:
            return httpx.Response(
                200,
                json=[
                    {
                        "HomeTeam": "DAL",
                        "AwayTeam": "PHI",
                        "DateTimeUTC": "2026-10-25T17:00:00Z",
                        "Status": "Scheduled",
                        "HomeScore": None,
                        "AwayScore": None,
                    }
                ],
            )
        if "TeamSeasonStats" in request.url.path:
            return httpx.Response(200, json=[{"Team": "DAL", "Games": 5, "PassingYards": 1000}])
        return httpx.Response(
            200,
            json=[
                {
                    "Team": "DAL",
                    "PlayerID": 1,
                    "FirstName": "Test",
                    "LastName": "Player",
                    "InjuryStatus": "Out",
                }
            ],
        )

    client = SportsDataIO("fixture-only-secret", True, httpx.MockTransport(handler))
    try:
        games, stats, injuries = await client.fetch("NFL", 2026)
        assert (
            len(calls) == 3
            and games[0].status == "scheduled"
            and stats[0].games == 5
            and injuries[0].status == "Out"
        )
    finally:
        await client.close()
    with pytest.raises(DataUnavailable):
        normalize_games("NFL", 2026, [{"IsScrambled": True}])


async def test_authorized_odds_mapping_margins_and_secret_redaction():
    from app.probability import devig

    now = utcnow().isoformat()
    response = [
        {
            "id": "fixture-event",
            "home_team": "Boston Celtics",
            "away_team": "New York Knicks",
            "commence_time": now,
            "bookmakers": [
                {
                    "key": "licensed-fixture",
                    "last_update": now,
                    "markets": [
                        {
                            "key": "h2h",
                            "outcomes": [
                                {"name": "Boston Celtics", "price": 1.8},
                                {"name": "New York Knicks", "price": 2.1},
                            ],
                        }
                    ],
                }
            ],
        }
    ]

    def handler(request):
        assert request.url.params["apiKey"] == "fixture-secret-not-real"
        return httpx.Response(200, json=response)

    client = TheOddsAPI("fixture-secret-not-real", httpx.MockTransport(handler))
    try:
        quotes = await client.fetch("NBA")
        assert quotes[0].home_team == "BOS" and quotes[0].away_team == "NYK"
        assert sum(devig([quotes[0].home_decimal, quotes[0].away_decimal])) == pytest.approx(1)
    finally:
        await client.close()
    denied = TheOddsAPI(
        "fixture-secret-not-real",
        httpx.MockTransport(lambda _: httpx.Response(401, json={"error": "fixture-secret-not-real"})),
    )
    try:
        with pytest.raises(DataUnavailable) as error:
            await denied.fetch("NFL")
        assert "fixture-secret" not in str(error.value)
    finally:
        await denied.close()


def test_store_retains_known_good_data_and_ignores_older_snapshots(ledger):
    from app.sports.types import TeamStatistics

    store = SportsStore(ledger.sessions)
    current = TeamStatistics(
        league="NFL", team="DAL", season=2026, games=4, metrics={"passing_yards": 1000}, source="fixture"
    )
    store.save("stats", [current], "fixture")
    old = current.model_copy(update={"games": 1, "observed_at": current.observed_at - timedelta(days=1)})
    store.save("stats", [old], "fixture")
    store.failure("fixture", "provider unavailable")
    assert store.records("stats", "NFL")[0].games == 4
    assert store.status()["feeds"][0]["status"] == "unavailable"
    assert "secret" not in json.dumps(store.status(), default=str)


def test_provider_explicit_utc_field_preserves_naive_utc_semantics():
    games = normalize_games(
        "NFL",
        2026,
        [
            {
                "HomeTeam": "DAL",
                "AwayTeam": "PHI",
                "DateTimeUTC": "2026-10-25T17:00:00",
                "Status": "Scheduled",
                "HomeScore": None,
                "AwayScore": None,
            }
        ],
    )
    assert games[0].starts_at.hour == 17 and games[0].starts_at.utcoffset() == timedelta(0)
