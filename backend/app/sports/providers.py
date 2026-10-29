"""Licensed read-only data adapters. Missing keys or trial entitlement fail closed."""

import math
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

import httpx

from ..domain import utcnow
from ..kalshi import DataUnavailable
from .types import Game, InjuryReport, OddsQuote, TeamStatistics, canonical_game_id, team_code

# Exact team-name matching, never fuzzy-match a sportsbook outcome to a different contract.
NBA_NAMES = dict(
    zip(
        [
            "ATL",
            "BOS",
            "BKN",
            "CHA",
            "CHI",
            "CLE",
            "DAL",
            "DEN",
            "DET",
            "GSW",
            "HOU",
            "IND",
            "LAC",
            "LAL",
            "MEM",
            "MIA",
            "MIL",
            "MIN",
            "NOP",
            "NYK",
            "OKC",
            "ORL",
            "PHI",
            "PHX",
            "POR",
            "SAC",
            "SAS",
            "TOR",
            "UTA",
            "WAS",
        ],
        [
            "Atlanta Hawks",
            "Boston Celtics",
            "Brooklyn Nets",
            "Charlotte Hornets",
            "Chicago Bulls",
            "Cleveland Cavaliers",
            "Dallas Mavericks",
            "Denver Nuggets",
            "Detroit Pistons",
            "Golden State Warriors",
            "Houston Rockets",
            "Indiana Pacers",
            "Los Angeles Clippers",
            "Los Angeles Lakers",
            "Memphis Grizzlies",
            "Miami Heat",
            "Milwaukee Bucks",
            "Minnesota Timberwolves",
            "New Orleans Pelicans",
            "New York Knicks",
            "Oklahoma City Thunder",
            "Orlando Magic",
            "Philadelphia 76ers",
            "Phoenix Suns",
            "Portland Trail Blazers",
            "Sacramento Kings",
            "San Antonio Spurs",
            "Toronto Raptors",
            "Utah Jazz",
            "Washington Wizards",
        ],
        strict=True,
    )
)
NFL_NAMES = dict(
    zip(
        [
            "ARI",
            "ATL",
            "BAL",
            "BUF",
            "CAR",
            "CHI",
            "CIN",
            "CLE",
            "DAL",
            "DEN",
            "DET",
            "GB",
            "HOU",
            "IND",
            "JAX",
            "KC",
            "LAC",
            "LAR",
            "LV",
            "MIA",
            "MIN",
            "NE",
            "NO",
            "NYG",
            "NYJ",
            "PHI",
            "PIT",
            "SEA",
            "SF",
            "TB",
            "TEN",
            "WAS",
        ],
        [
            "Arizona Cardinals",
            "Atlanta Falcons",
            "Baltimore Ravens",
            "Buffalo Bills",
            "Carolina Panthers",
            "Chicago Bears",
            "Cincinnati Bengals",
            "Cleveland Browns",
            "Dallas Cowboys",
            "Denver Broncos",
            "Detroit Lions",
            "Green Bay Packers",
            "Houston Texans",
            "Indianapolis Colts",
            "Jacksonville Jaguars",
            "Kansas City Chiefs",
            "Los Angeles Chargers",
            "Los Angeles Rams",
            "Las Vegas Raiders",
            "Miami Dolphins",
            "Minnesota Vikings",
            "New England Patriots",
            "New Orleans Saints",
            "New York Giants",
            "New York Jets",
            "Philadelphia Eagles",
            "Pittsburgh Steelers",
            "Seattle Seahawks",
            "San Francisco 49ers",
            "Tampa Bay Buccaneers",
            "Tennessee Titans",
            "Washington Commanders",
        ],
        strict=True,
    )
)


def parse_time(value: str, *, provider_eastern=False, provider_utc=False) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        if provider_utc:
            result = result.replace(tzinfo=UTC)
        elif provider_eastern:
            from zoneinfo import ZoneInfo

            result = result.replace(tzinfo=ZoneInfo("America/New_York"))
        else:
            raise DataUnavailable("Provider timestamp lacks timezone")
    return result.astimezone(UTC)


class ProviderClient:
    def __init__(self, transport=None):
        self.client = httpx.AsyncClient(timeout=30, transport=transport, follow_redirects=False)
        self.last_health = {"http_status": None, "quota": None, "retry_after_seconds": None}

    async def close(self):
        await self.client.aclose()

    async def get(self, url, headers=None, params=None):
        # Never include a credential-bearing URL, headers, or response body in errors/logs.
        try:
            response = await self.client.get(url, headers=headers, params=params)
        except httpx.HTTPError:
            raise DataUnavailable("Licensed provider network request failed") from None
        quota = {}
        for header, name in [
            ("x-requests-remaining", "remaining"),
            ("x-requests-used", "used"),
            ("x-requests-last", "last_request_credits"),
        ]:
            value = response.headers.get(header, "")
            if value.isdigit():
                quota[name] = int(value)
        retry = response.headers.get("retry-after", "")
        retry_seconds = None
        try:
            if retry.isdigit():
                retry_seconds = int(retry)
            elif retry:
                retry_at = parsedate_to_datetime(retry)
                retry_seconds = max(0, math.ceil((retry_at.astimezone(UTC) - utcnow()).total_seconds()))
        except (ValueError, TypeError, OverflowError):
            pass
        self.last_health = {
            "http_status": response.status_code,
            "quota": quota or None,
            "retry_after_seconds": retry_seconds,
        }
        if response.status_code != 200:
            # Provider messages may echo keys or URLs; retain only known error codes.
            codes = {
                "MISSING_KEY": "credential_missing",
                "INVALID_KEY": "credential_invalid",
                "OUT_OF_USAGE_CREDITS": "quota_exhausted",
                "NO_ACCESS": "subscription_access_denied",
            }
            try:
                payload = response.json()
                code = payload.get("error_code") if isinstance(payload, dict) else None
            except ValueError:
                code = None
            if not isinstance(code, str):
                code = None
            reason = codes.get(
                code,
                "rate_limited"
                if response.status_code == 429
                else "access_denied"
                if response.status_code in {401, 403}
                else "provider_unavailable",
            )
            raise DataUnavailable(f"Licensed provider returned HTTP {response.status_code}: {reason}")
        try:
            data = response.json()
        except ValueError:
            raise DataUnavailable("Invalid provider JSON") from None
        if not isinstance(data, list):
            raise DataUnavailable("Provider list response required")
        return data


class SportsDataIO(ProviderClient):
    def __init__(self, key: str, production_access: bool, transport=None):
        super().__init__(transport)
        self.key, self.production_access = key, production_access

    async def fetch(self, league: str, season: int):
        if not self.key:
            raise DataUnavailable("SPORTSDATAIO_API_KEY is missing")
        if not self.production_access:
            raise DataUnavailable(
                "Production data entitlement must be confirmed; scrambled trial data is prohibited"
            )
        sport = league.lower()
        base = f"https://api.sportsdata.io/v3/{sport}"
        headers = {"Ocp-Apim-Subscription-Key": self.key}
        games_path = (
            f"scores/json/ScoresBySeason/{season}" if league == "NFL" else f"scores/json/Games/{season}"
        )
        stats_path = (
            f"scores/json/TeamSeasonStats/{season}"
            if league == "NFL"
            else f"stats/json/TeamSeasonStats/{season}"
        )
        games = await self.get(f"{base}/{games_path}", headers=headers)
        stats = await self.get(f"{base}/{stats_path}", headers=headers)
        players = await self.get(f"{base}/scores/json/Players", headers=headers)
        return (
            normalize_games(league, season, games),
            normalize_stats(league, season, stats),
            normalize_injuries(league, players),
        )


def normalize_games(league, season, rows):
    result = []
    statuses = {
        "Scheduled": "scheduled",
        "InProgress": "in_progress",
        "Final": "final",
        "F/OT": "final",
        "Canceled": "canceled",
        "Postponed": "canceled",
    }
    for row in rows:
        if row.get("IsScrambled"):
            raise DataUnavailable("Scrambled provider data rejected")
        time = row.get("DateTimeUTC") or row.get("DateTime") or row.get("Date")
        start = parse_time(
            time, provider_eastern=not bool(row.get("DateTimeUTC")), provider_utc=bool(row.get("DateTimeUTC"))
        )
        home, away = team_code(league, row["HomeTeam"]), team_code(league, row["AwayTeam"])
        status = statuses.get(row.get("Status"))
        if status is None:
            raise DataUnavailable("Unknown provider game status")
        day = start.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York")).date()
        result.append(
            Game(
                game_id=canonical_game_id(league, day, away, home),
                league=league,
                season=season,
                game_date=day,
                starts_at=start,
                home_team=home,
                away_team=away,
                home_score=row.get("HomeScore"),
                away_score=row.get("AwayScore"),
                status=status,
                result_available_at=start + timedelta(hours=6 if league == "NFL" else 4)
                if status == "final"
                else None,
                source="sportsdataio-production",
                observed_at=utcnow(),
            )
        )
    return result


def normalize_stats(league, season, rows):
    if not rows or any(row.get("IsScrambled") for row in rows):
        raise DataUnavailable("Missing or scrambled team statistics rejected")
    result = []
    for row in rows:
        games = int(row.get("Games", row.get("Played", 0)))
        metrics = {
            k: float(row[k])
            for k in [
                "Points",
                "OpponentPoints",
                "Score",
                "OpponentScore",
                "Possessions",
                "Assists",
                "Rebounds",
                "Turnovers",
                "PassingYards",
                "RushingYards",
                "OpponentPassingYards",
                "OpponentRushingYards",
            ]
            if row.get(k) is not None
        }
        if any(not math.isfinite(v) for v in metrics.values()):
            raise DataUnavailable("Nonfinite team statistics rejected")
        if league == "NBA" and metrics.get("Possessions", 0) > 0:
            for key, name in [("Points", "offensive_rating"), ("OpponentPoints", "defensive_rating")]:
                if key in metrics:
                    metrics[name] = 100 * metrics[key] / metrics["Possessions"]
            if "offensive_rating" in metrics and "defensive_rating" in metrics:
                metrics["net_rating"] = metrics["offensive_rating"] - metrics["defensive_rating"]
        result.append(
            TeamStatistics(
                league=league,
                team=team_code(league, row["Team"]),
                season=season,
                games=games,
                metrics=metrics,
                source="sportsdataio-production",
            )
        )
    return result


def normalize_injuries(league, rows):
    if not rows or any("InjuryStatus" not in row or row.get("IsScrambled") for row in rows):
        raise DataUnavailable("Roster does not include injury status coverage")
    # Include healthy players so an empty injured-player list cannot be confused with missing coverage.
    return [
        InjuryReport(
            league=league,
            team=team_code(league, row["Team"]),
            player_id=str(row["PlayerID"]),
            player_name=f"{row.get('FirstName', '')} {row.get('LastName', '')}".strip(),
            status=row.get("InjuryStatus") or "Unknown",
            body_part=row.get("InjuryBodyPart"),
            source="sportsdataio-production",
        )
        for row in rows
        if row.get("Team")
    ]


class TheOddsAPI(ProviderClient):
    def __init__(self, key, transport=None):
        super().__init__(transport)
        self.key = key

    async def fetch(self, league):
        if not self.key:
            raise DataUnavailable("ODDS_API_KEY is missing")
        sport = "americanfootball_nfl" if league == "NFL" else "basketball_nba"
        rows = await self.get(
            f"https://api.the-odds-api.com/v4/sports/{sport}/odds",
            params={
                "apiKey": self.key,
                "regions": "us",
                "markets": "h2h",
                "oddsFormat": "decimal",
                "dateFormat": "iso",
            },
        )
        names = NBA_NAMES if league == "NBA" else NFL_NAMES
        reverse = {name: code for code, name in names.items()}
        quotes = []
        for row in rows:
            if row["home_team"] not in reverse or row["away_team"] not in reverse:
                continue
            for book in row.get("bookmakers", []):
                for market in book.get("markets", []):
                    if market["key"] != "h2h":
                        continue
                    outcomes = {outcome["name"]: outcome["price"] for outcome in market["outcomes"]}
                    if set(outcomes) not in [
                        {row["home_team"], row["away_team"]},
                        {row["home_team"], row["away_team"], "Draw"},
                    ] or len(outcomes) != len(market["outcomes"]):
                        continue
                    quotes.append(
                        OddsQuote(
                            league=league,
                            event_id=row["id"],
                            starts_at=parse_time(row["commence_time"]),
                            home_team=reverse[row["home_team"]],
                            away_team=reverse[row["away_team"]],
                            bookmaker=book["key"],
                            home_decimal=outcomes[row["home_team"]],
                            away_decimal=outcomes[row["away_team"]],
                            draw_decimal=outcomes.get("Draw"),
                            updated_at=parse_time(market.get("last_update") or book["last_update"]),
                        )
                    )
        return quotes
