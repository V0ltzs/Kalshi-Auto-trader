from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "paper_account"
    id: Mapped[int] = mapped_column(primary_key=True)
    initial_cash: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    cash: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    allocation: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    reserve: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    day_pnl: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    day: Mapped[str] = mapped_column(String(10))
    day_equity: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    halted: Mapped[bool] = mapped_column(Boolean, default=False)


class Trade(Base):
    __tablename__ = "paper_trades"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    ticker: Mapped[str] = mapped_column(String(200))
    event_ticker: Mapped[str] = mapped_column(String(200))
    side: Mapped[str] = mapped_column(String(3))
    quantity: Mapped[int] = mapped_column(Integer)
    requested_quantity: Mapped[int] = mapped_column(Integer)
    cost: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    fees: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    status: Mapped[str] = mapped_column(String(20), default="open")
    payout: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    forecast: Mapped[str] = mapped_column(Text)
    fills: Mapped[str] = mapped_column(Text)


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[str] = mapped_column(String(50))
    detail: Mapped[str] = mapped_column(Text)


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(200))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str] = mapped_column(Text)


class PositionMark(Base):
    __tablename__ = "position_marks"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    liquidation_value: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class PositionGroup(Base):
    __tablename__ = "position_groups"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    groups: Mapped[str] = mapped_column(Text)


class EquityDay(Base):
    __tablename__ = "equity_days"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    baseline_equity: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    high_water: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class SportsRecord(Base):
    __tablename__ = "sports_records"
    key: Mapped[str] = mapped_column(String(250), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    league: Mapped[str] = mapped_column(String(10), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str] = mapped_column(Text)


class FeedRun(Base):
    __tablename__ = "feed_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(100))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[str] = mapped_column(Text)


class RiskPolicy(Base):
    __tablename__ = "risk_policy"
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".01"))
    event_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".03"))
    drawdown_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".05"))
    probability_threshold: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".95"))
    minimum_roi: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".02"))


class BotState(Base):
    __tablename__ = "paper_bot_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    owner: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="Automatic paper trading OFF")
    interval: Mapped[int] = mapped_column(Integer, default=60)


class WorkerHealth(Base):
    __tablename__ = "paper_worker_health"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner: Mapped[str] = mapped_column(String(40))
    heartbeat: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_success: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    phase: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class PaperAttempt(Base):
    __tablename__ = "paper_order_attempts"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[str] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(40), nullable=True)
    generation: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class TradeContext(Base):
    __tablename__ = "paper_trade_context"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[str] = mapped_column(Text)


class BookConsumption(Base):
    __tablename__ = "paper_book_consumption"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)


class PerformancePoint(Base):
    __tablename__ = "paper_performance"
    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    equity: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    cash: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    realized: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    unrealized: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    marks_complete: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(40))


class ForecastOutcome(Base):
    __tablename__ = "paper_forecast_outcomes"
    request_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[str] = mapped_column(Text)


class MarketObservation(Base):
    __tablename__ = "paper_market_observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(200), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload: Mapped[str] = mapped_column(Text)


class ResearchDecision(Base):
    __tablename__ = "research_decisions"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(200), index=True)
    side: Mapped[str] = mapped_column(String(3))
    game_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    target_team: Mapped[str | None] = mapped_column(String(20), nullable=True)
    game_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    league: Mapped[str] = mapped_column(String(10), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    model_version: Mapped[str] = mapped_column(String(200), index=True)
    model_probability: Mapped[Decimal | None] = mapped_column(Numeric(20, 12), nullable=True)
    conservative_probability: Mapped[Decimal] = mapped_column(Numeric(20, 12))
    expected_roi: Mapped[Decimal | None] = mapped_column(Numeric(20, 12), nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    fee: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    liquidity: Mapped[int] = mapped_column(Integer)
    eligible: Mapped[bool] = mapped_column(Boolean)
    rejection_category: Mapped[str] = mapped_column(String(40))
    payload: Mapped[str] = mapped_column(Text)


class ObservationSettlement(Base):
    __tablename__ = "research_observation_settlements"
    ticker: Mapped[str] = mapped_column(String(200), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30))
    payload: Mapped[str] = mapped_column(Text)


def make_database(url: str):
    from .forward import schema as forward_schema  # noqa: F401 — additive prospective/operational tables.
    from .learning import schema  # noqa: F401 — register additive research tables before create_all.
    from .migrations import upgrade

    kwargs = {"connect_args": {"check_same_thread": False, "timeout": 30}} if url.startswith("sqlite") else {}
    if not url.startswith("sqlite"):
        kwargs.update(connect_args={"connect_timeout": 5}, pool_timeout=5)
    engine = create_engine(url, pool_pre_ping=True, **kwargs)
    upgrade(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)
