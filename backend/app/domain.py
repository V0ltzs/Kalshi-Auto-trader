from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


def utcnow() -> datetime:
    return datetime.now(UTC)


class Level(BaseModel):
    price: Decimal = Field(gt=0, lt=1)
    quantity: int = Field(gt=0)


class Market(BaseModel):
    ticker: str
    event_ticker: str
    league: str
    title: str
    rules: str
    status: str
    close_time: datetime
    observed_at: datetime = Field(default_factory=utcnow)
    yes_bid: Decimal | None = Field(default=None, ge=0, le=1)
    yes_ask: Decimal | None = Field(default=None, ge=0, le=1)
    no_bid: Decimal | None = Field(default=None, ge=0, le=1)
    no_ask: Decimal | None = Field(default=None, ge=0, le=1)
    volume: Decimal = Decimal(0)
    yes_asks: list[Level] = Field(default_factory=list)
    no_asks: list[Level] = Field(default_factory=list)
    correlation_groups: list[str] = Field(default_factory=list)
    game_id: str | None = None
    outcome_team: str | None = None
    fee_verified: bool = False
    fee_multiplier: Decimal = Field(default=Decimal(1), gt=0)
    market_type: str | None = None
    notional_value: Decimal | None = None
    yes_sub_title: str | None = None
    rules_verified: bool = False
    quote_source: str | None = None
    fee_type: str | None = None
    fee_document_verified_at: datetime | None = None
    fee_document_sha256: str | None = None

    @model_validator(mode="after")
    def aware(self):
        if self.close_time.tzinfo is None or self.observed_at.tzinfo is None:
            raise ValueError("market timestamps must include timezone")
        return self

    def fresh(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        age = (now - self.observed_at).total_seconds()
        return 0 <= age <= 60 and self.close_time > now and self.status in {"open", "active"}


class Forecast(BaseModel):
    raw_probability: Decimal = Field(ge=0, le=1)
    calibrated_probability: Decimal | None = Field(default=None, ge=0, le=1)
    conservative_probability: Decimal = Field(ge=0, le=1)
    uncertainty: Decimal = Field(ge=0, le=1)
    no_conservative_probability: Decimal | None = Field(default=None, ge=0, le=1)
    no_calibrated_probability: Decimal | None = Field(default=None, ge=0, le=1)
    basis: str = "provisional"
    disagreement: Decimal = Field(default=Decimal(0), ge=0, le=1)
    data_quality: int = Field(ge=0, le=100)
    model_version: str
    timestamp: datetime = Field(default_factory=utcnow)
    validated: bool = False
    provisional: bool = True
    factors: list[str]

    @model_validator(mode="after")
    def consistent(self):
        ceiling = (
            self.calibrated_probability if self.calibrated_probability is not None else self.raw_probability
        )
        if self.conservative_probability > ceiling:
            raise ValueError("Conservative probability exceeds the central estimate")
        if self.no_conservative_probability is not None and self.no_conservative_probability > 1 - ceiling:
            raise ValueError("Conservative NO probability exceeds the complementary central estimate")
        if self.no_calibrated_probability is not None and (
            self.no_calibrated_probability > 1 - ceiling
            or (self.no_conservative_probability or 0) > self.no_calibrated_probability
        ):
            raise ValueError("Inconsistent independent NO probabilities")
        if self.timestamp.tzinfo is None:
            raise ValueError("Forecast timestamp must include timezone")
        return self


class PaperOrderRequest(BaseModel):
    request_id: str = Field(min_length=8, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    ticker: str = Field(min_length=1, max_length=200)
    side: Literal["yes", "no"]
    quantity: int = Field(gt=0, le=100000)
    limit_price: Decimal = Field(gt=0, lt=1)
    acknowledge_provisional: bool = False


class RiskPolicyRequest(BaseModel):
    trade_fraction: Decimal = Field(default=Decimal(".01"), gt=0, le=Decimal(".01"), decimal_places=6)
    event_fraction: Decimal = Field(default=Decimal(".03"), gt=0, le=Decimal(".03"), decimal_places=6)
    drawdown_fraction: Decimal = Field(default=Decimal(".05"), gt=0, le=Decimal(".05"), decimal_places=6)
    probability_threshold: Decimal = Field(default=Decimal(".95"), ge=Decimal(".95"), le=1, decimal_places=6)
    minimum_roi: Decimal = Field(default=Decimal(".02"), ge=Decimal(".02"), le=1, decimal_places=6)
    allocation_fraction: Decimal = Field(default=Decimal(".70"), gt=0, le=Decimal(".70"), decimal_places=4)
    authorize_allocation_increase: bool = False


class BotControlRequest(BaseModel):
    enabled: bool
    scan_interval_seconds: int | None = Field(default=None, ge=30, le=3600)
