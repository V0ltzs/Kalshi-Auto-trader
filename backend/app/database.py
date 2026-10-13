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


class RiskPolicy(Base):
    __tablename__ = "risk_policy"
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".01"))
    event_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".03"))
    drawdown_fraction: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".05"))
    probability_threshold: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".95"))
    minimum_roi: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(".02"))


def make_database(url: str):
    kwargs = {"connect_args": {"check_same_thread": False, "timeout": 30}} if url.startswith("sqlite") else {}
    engine = create_engine(url, **kwargs)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)
