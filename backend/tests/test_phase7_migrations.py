"""Real PostgreSQL plus SQLite migrations; only new isolated test schemas are touched."""

import json
import shutil
from decimal import Decimal

import pytest
from app.database import Account
from app.migrations import DIRECTORY, MigrationError, upgrade
from app.paper import PaperEngine
from phase7_helpers import durable_db  # noqa: F401
from sqlalchemy import inspect, select, text


def test_repeatable_adoption_preserves_financial_records(durable_db):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, Decimal(1000))
    paper.halt()
    with sessions() as s:
        before = s.execute(select(Account.__table__)).one()
    assert upgrade(engine) == ["0001_phase6", "0002_forward"]
    with sessions() as s:
        assert s.execute(select(Account.__table__)).one() == before
        assert s.scalar(select(Account.halted)) is True
        assert s.execute(text("SELECT count(*) FROM schema_migrations")).scalar() == 2


def test_changed_and_unknown_migrations_fail_without_modification(durable_db, tmp_path):
    engine, _ = durable_db
    directory = tmp_path / "migrations"
    shutil.copytree(DIRECTORY, directory, ignore=shutil.ignore_patterns("__pycache__"))
    path = directory / "0001_phase6.json"
    path.write_text(path.read_text() + "\n")
    with pytest.raises(MigrationError, match="Unknown or changed"):
        upgrade(engine, directory)
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM schema_migrations")) == 2


def test_failed_ddl_revision_rolls_back_without_destroying_data(durable_db, tmp_path):
    engine, sessions = durable_db
    PaperEngine(engine, sessions, Decimal(1000)).halt()
    directory = tmp_path / "migrations"
    shutil.copytree(DIRECTORY, directory, ignore=shutil.ignore_patterns("__pycache__"))
    migration = {
        "revision": "0003_failed",
        "columns": {},
        "sqlite": ["CREATE TABLE phase7_interrupted(id INTEGER)", "THIS IS INVALID SQL"],
        "postgresql": ["CREATE TABLE phase7_interrupted(id INTEGER)", "THIS IS INVALID SQL"],
    }
    (directory / "0003_failed.json").write_text(json.dumps(migration))
    with pytest.raises(Exception):
        upgrade(engine, directory)
    assert "phase7_interrupted" not in inspect(engine).get_table_names()
    with sessions() as s:
        assert s.get(Account, 1).halted and s.get(Account, 1).cash == 1000
