"""Published factual game results; upstream predictions/odds are never imported as ML features."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from ..domain import utcnow
from ..kalshi import DataUnavailable
from .types import Game, canonical_game_id, team_code

NFL_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
NBA_URL = "https://raw.githubusercontent.com/fivethirtyeight/data/master/nba-elo/nbaallelo.csv"


def parse_nfl(text: str, observed_at: datetime | None = None) -> list[Game]:
    observed_at = observed_at or utcnow()
    games = []
    for row in csv.DictReader(io.StringIO(text)):
        day = datetime.strptime(row["gameday"], "%Y-%m-%d").date()
        time = row.get("gametime") or "23:59"
        local = datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=ZoneInfo("America/New_York"))
        start = local.astimezone(UTC)
        final = (
            row["home_score"] != "" and row["away_score"] != "" and start + timedelta(hours=6) <= observed_at
        )
        home, away = team_code("NFL", row["home_team"]), team_code("NFL", row["away_team"])
        games.append(
            Game(
                game_id=canonical_game_id("NFL", day, away, home),
                league="NFL",
                season=int(row["season"]),
                game_date=day,
                starts_at=start,
                home_team=home,
                away_team=away,
                home_score=int(row["home_score"]) if final else None,
                away_score=int(row["away_score"]) if final else None,
                status="final" if final else "scheduled",
                neutral=row.get("location") == "Neutral",
                result_available_at=start + timedelta(hours=6) if final else None,
                source="nflverse-nfldata",
                observed_at=observed_at,
                time_precision="datetime" if row.get("gametime") else "date",
            )
        )
    return games


def parse_nba(text: str, observed_at: datetime | None = None) -> list[Game]:
    observed_at = observed_at or utcnow()
    games = {}
    for row in csv.DictReader(io.StringIO(text)):
        if row["lg_id"] != "NBA" or row["game_location"] == "A":
            continue
        if row["game_location"] == "N" and row["_iscopy"] != "0":
            continue
        day = datetime.strptime(row["date_game"], "%m/%d/%Y").date()
        start = datetime.combine(day, datetime.min.time(), UTC)
        if start + timedelta(days=1) > observed_at:
            continue
        home, away = team_code("NBA", row["team_id"]), team_code("NBA", row["opp_id"])
        game = Game(
            game_id=canonical_game_id("NBA", day, away, home),
            league="NBA",
            season=int(row["year_id"]),
            game_date=day,
            starts_at=start,
            home_team=home,
            away_team=away,
            home_score=int(row["pts"]),
            away_score=int(row["opp_pts"]),
            status="final",
            neutral=row["game_location"] == "N",
            result_available_at=start + timedelta(days=1),
            source="fivethirtyeight-nba-results",
            observed_at=observed_at,
            time_precision="date",
        )
        games[game.game_id] = game
    return list(games.values())


async def download_history(league: str, directory: Path, transport=None):
    url = NFL_URL if league == "NFL" else NBA_URL
    async with httpx.AsyncClient(timeout=60, transport=transport, follow_redirects=False) as client:
        try:
            response = await client.get(url)
            response.raise_for_status()
        except httpx.HTTPError:
            raise DataUnavailable(f"{league} published history download failed") from None
    digest = hashlib.sha256(response.content).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    filename = directory / f"{league.lower()}-{digest[:16]}.csv"
    if not filename.exists():
        filename.write_bytes(response.content)
    fetched = utcnow()
    games = (parse_nfl if league == "NFL" else parse_nba)(response.text, fetched)
    if not games:
        raise DataUnavailable("Historical source contained no games")
    provenance = {
        "league": league,
        "source_url": url,
        "sha256": digest,
        "observed_at": fetched.isoformat(),
        "games": len(games),
        "last_result_date": max(g.game_date for g in games if g.status == "final").isoformat(),
        "historical_availability": "NFL results assumed available six hours after kickoff; NBA date-only results next UTC day. Not archived live snapshots.",
        "excluded_features": ["upstream Elo", "upstream forecasts", "sportsbook odds", "Kalshi prices"],
    }
    filename.with_suffix(".json").write_text(json.dumps(provenance, indent=2))
    return games, provenance


def parse_nba_schedule(rows, observed_at=None):
    from .providers import parse_time

    observed_at = observed_at or utcnow()
    games = []
    for row in rows:
        if row.get("season_type") not in (2, 3):
            continue  # Models deliberately exclude exhibition/preseason games.
        start = row.get("game_date_time")
        if start is None:
            start = parse_time(row["date"])
        if start.tzinfo is None:
            raise DataUnavailable("Archive game start lacks timezone")
        start = start.astimezone(UTC)
        day = row.get("game_date") or start.astimezone(ZoneInfo("America/New_York")).date()
        if isinstance(day, str):
            day = datetime.fromisoformat(day).date()
        home, away = team_code("NBA", row["home_abbreviation"]), team_code("NBA", row["away_abbreviation"])
        from .providers import NBA_NAMES

        if home == away or home not in NBA_NAMES or away not in NBA_NAMES:
            continue  # Unresolved NBA Cup/play-in placeholders are not modeled as real teams.
        completed = bool(row.get("status_type_completed")) and start + timedelta(hours=4) <= observed_at
        status = "final" if completed else "scheduled"
        if row.get("status_type_name") in {"STATUS_CANCELED", "STATUS_POSTPONED"}:
            status = "canceled"
        games.append(
            Game(
                game_id=canonical_game_id("NBA", day, away, home),
                league="NBA",
                season=int(row["season"]),
                game_date=day,
                starts_at=start,
                home_team=home,
                away_team=away,
                home_score=int(row["home_score"]) if completed else None,
                away_score=int(row["away_score"]) if completed else None,
                status=status,
                neutral=bool(row.get("neutral_site")),
                result_available_at=start + timedelta(hours=4) if completed else None,
                source="sportsdataverse-espn-nba",
                observed_at=observed_at,
            )
        )
    return games


async def download_nba_archive(directory: Path, start_season=2012, end_season=None, transport=None):
    import pyarrow.parquet as pq

    now = utcnow()
    end_season = end_season or (now.year if now.month < 7 else now.year + 1)
    directory.mkdir(parents=True, exist_ok=True)
    all_games = []
    files = []
    async with httpx.AsyncClient(timeout=60, transport=transport, follow_redirects=True) as client:
        for season in range(start_season, end_season + 1):
            url = f"https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_schedules/nba_schedule_{season}.parquet"
            try:
                response = await client.get(url)
                response.raise_for_status()
            except httpx.HTTPError:
                raise DataUnavailable(f"NBA published schedule season {season} unavailable") from None
            digest = hashlib.sha256(response.content).hexdigest()
            filename = directory / f"nba-{season}-{digest[:16]}.parquet"
            if not filename.exists():
                filename.write_bytes(response.content)
            games = parse_nba_schedule(pq.read_table(io.BytesIO(response.content)).to_pylist(), now)
            all_games.extend(games)
            files.append(
                {"season": season, "source_url": url, "sha256": digest, "accepted_games": len(games)}
            )
    if not all_games:
        raise DataUnavailable("NBA archive contained no games")
    meta = {
        "league": "NBA",
        "observed_at": now.isoformat(),
        "files": files,
        "games": len(all_games),
        "source_url": "https://github.com/sportsdataverse/sportsdataverse-data",
        "last_result_date": max(g.game_date for g in all_games if g.status == "final").isoformat(),
        "historical_availability": "Results replayed no earlier than four hours after scheduled tipoff; archives are not live point-in-time snapshots.",
        "excluded_features": ["sportsbook odds", "upstream predictions", "Kalshi prices"],
    }
    (directory / "nba-provenance.json").write_text(json.dumps(meta, indent=2))
    return all_games, meta


async def download_public_stats(league: str, season: int, directory: Path, transport=None):
    from collections import defaultdict

    from .types import TeamStatistics

    now = utcnow()
    directory.mkdir(parents=True, exist_ok=True)
    if league == "NFL":
        url = f"https://github.com/nflverse/nflverse-data/releases/download/stats_team/stats_team_week_{season}.csv"
    else:
        url = f"https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_team_boxscores/team_box_{season}.parquet"
    async with httpx.AsyncClient(timeout=60, transport=transport, follow_redirects=True) as client:
        try:
            r = await client.get(url)
            r.raise_for_status()
        except httpx.HTTPError:
            raise DataUnavailable(f"{league} published team statistics unavailable") from None
    digest = hashlib.sha256(r.content).hexdigest()
    filename = directory / f"{league.lower()}-stats-{season}-{digest[:16]}"
    filename.write_bytes(r.content)
    if league == "NBA":
        import pyarrow.parquet as pq

        rows = pq.read_table(io.BytesIO(r.content)).to_pylist()
    else:
        rows = list(csv.DictReader(io.StringIO(r.text)))
    totals = defaultdict(lambda: defaultdict(float))
    games = defaultdict(int)
    latest = {}
    for row in rows:
        code = team_code(league, row["team_abbreviation"] if league == "NBA" else row["team"])
        if league == "NBA":
            from .providers import NBA_NAMES

            if row.get("season_type") not in (2, 3) or code not in NBA_NAMES:
                continue
        games[code] += 1
        if league == "NBA":
            for key in [
                "team_score",
                "opponent_team_score",
                "field_goals_attempted",
                "free_throws_attempted",
                "offensive_rebounds",
                "total_turnovers",
                "total_rebounds",
                "assists",
            ]:
                value = row.get(key)
                if value is not None:
                    totals[code][key] += float(value)
            time = row["game_date_time"].astimezone(UTC) + timedelta(hours=4)
            latest[code] = max(latest.get(code, time), time)
        else:
            for key in [
                "passing_epa",
                "rushing_epa",
                "attempts",
                "sacks_suffered",
                "carries",
                "passing_yards",
                "rushing_yards",
                "completions",
                "passing_tds",
                "rushing_tds",
            ]:
                if row.get(key) not in (None, ""):
                    totals[code][key] += float(row[key])
    result = []
    for code, metrics in totals.items():
        if league == "NBA":
            possessions = (
                metrics.get("field_goals_attempted", 0)
                - metrics.get("offensive_rebounds", 0)
                + metrics.get("total_turnovers", 0)
                + 0.44 * metrics.get("free_throws_attempted", 0)
            )
            if possessions > 0:
                metrics["estimated_possessions"] = possessions
                metrics["offensive_rating_estimate"] = 100 * metrics["team_score"] / possessions
                metrics["defensive_rating_estimate"] = 100 * metrics["opponent_team_score"] / possessions
                metrics["net_rating_estimate"] = (
                    metrics["offensive_rating_estimate"] - metrics["defensive_rating_estimate"]
                )
        else:
            plays = metrics.get("attempts", 0) + metrics.get("sacks_suffered", 0) + metrics.get("carries", 0)
            if plays > 0:
                metrics["epa_per_pass_or_rush_play"] = (
                    metrics.get("passing_epa", 0) + metrics.get("rushing_epa", 0)
                ) / plays
        result.append(
            TeamStatistics(
                league=league,
                team=code,
                season=season,
                games=games[code],
                metrics=dict(metrics),
                source="nflverse-team-stats" if league == "NFL" else "sportsdataverse-nba-boxscores",
                observed_at=latest.get(code, now),
            )
        )
    return result, {"source_url": url, "sha256": digest, "rows": len(rows), "season": season}
