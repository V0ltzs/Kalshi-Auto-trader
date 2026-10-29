from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class ForwardPrediction(Base):
    __tablename__ = "forward_predictions"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    league: Mapped[str] = mapped_column(String(3), index=True)
    event_id: Mapped[str] = mapped_column(String(250), index=True)
    ticker: Mapped[str] = mapped_column(String(200), index=True)
    target_team: Mapped[str] = mapped_column(String(20))
    model_version: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(20))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    validity: Mapped[str] = mapped_column(String(40))
    payload_sha256: Mapped[str] = mapped_column(String(64))
    payload: Mapped[str] = mapped_column(Text)


class ForwardEvent(Base):
    __tablename__ = "forward_events"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    prediction_id: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[str] = mapped_column(Text)


class ForwardProtocol(Base):
    __tablename__ = "forward_protocols"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    league: Mapped[str] = mapped_column(String(3), index=True)
    challenger: Mapped[str] = mapped_column(String(200), unique=True)
    champion: Mapped[str] = mapped_column(String(200))
    generation: Mapped[int] = mapped_column(Integer)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str] = mapped_column(Text)


class ForwardReview(Base):
    __tablename__ = "forward_reviews"
    protocol_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str] = mapped_column(Text)


class TrainingControl(Base):
    __tablename__ = "learning_training_control"
    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)


class MaintenanceRun(Base):
    __tablename__ = "maintenance_runs"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    payload: Mapped[str] = mapped_column(Text)


class ResourceMeasurement(Base):
    __tablename__ = "resource_measurements"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[str] = mapped_column(Text)
