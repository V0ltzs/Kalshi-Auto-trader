from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..domain import utcnow

League = Literal["NFL", "NBA"]

NFL_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LAR", "LA": "LAR", "WSH": "WAS", "JAC": "JAX"}
NBA_ALIASES = {
    "BRK": "BKN",
    "NJN": "BKN",
    "CHO": "CHA",
    "CHH": "CHA",
    "PHO": "PHX",
    "NOR": "NOP",
    "NOK": "NOP",
    "NY": "NYK",
    "SA": "SAS",
    "GS": "GSW",
    "NO": "NOP",
    "UTAH": "UTA",
    "WSH": "WAS",
}


def team_code(league: str, code: str) -> str:
    code = code.upper().strip()
    return (NFL_ALIASES if league == "NFL" else NBA_ALIASES).get(code, code)


class Game(BaseModel):
    game_id: str
    league: League
    season: int
    game_date: date
    starts_at: datetime
    home_team: str
    away_team: str
    home_score: int | None = Field(default=None, ge=0)
    away_score: int | None = Field(default=None, ge=0)
    status: Literal["scheduled", "in_progress", "final", "canceled"]
    neutral: bool = False
    result_available_at: datetime | None = None
    source: str
    observed_at: datetime = Field(default_factory=utcnow)
    time_precision: Literal["datetime", "date"] = "datetime"

    @model_validator(mode="after")
    def valid(self):
        if self.starts_at.tzinfo is None or self.observed_at.tzinfo is None:
            raise ValueError("UTC-aware game timestamps required")
        if self.result_available_at and (
            self.result_available_at.tzinfo is None or self.result_available_at <= self.starts_at
        ):
            raise ValueError("Result availability must follow start time")
        if self.status == "final" and (
            self.home_score is None or self.away_score is None or self.result_available_at is None
        ):
            raise ValueError("Final game must have verified scores and availability time")
        if self.home_team == self.away_team:
            raise ValueError("Different teams required")
        return self


class TeamStatistics(BaseModel):
    league: League
    team: str
    season: int
    games: int = Field(ge=0)
    metrics: dict[str, float]
    source: str
    observed_at: datetime = Field(default_factory=utcnow)


class InjuryReport(BaseModel):
    league: League
    team: str
    player_id: str
    player_name: str
    status: str
    body_part: str | None = None
    source: str
    observed_at: datetime = Field(default_factory=utcnow)


class OddsQuote(BaseModel):
    league: League
    event_id: str
    starts_at: datetime
    home_team: str
    away_team: str
    bookmaker: str
    home_decimal: float = Field(gt=1)
    away_decimal: float = Field(gt=1)
    draw_decimal: float | None = Field(default=None, gt=1)
    updated_at: datetime
    observed_at: datetime = Field(default_factory=utcnow)
    source: str = "the-odds-api"

    @model_validator(mode="after")
    def aware(self):
        if any(t.tzinfo is None for t in [self.starts_at, self.updated_at, self.observed_at]):
            raise ValueError("Odds timestamps must include timezone")
        return self


def canonical_game_id(league: str, day: date, away: str, home: str) -> str:
    return f"{league}:{day.isoformat()}:{team_code(league, away)}:{team_code(league, home)}"
