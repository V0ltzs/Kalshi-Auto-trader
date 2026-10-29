"""Explicit isolated SQLite/PostgreSQL test schemas. Synthetic financial fixtures only."""

import os
import uuid
from pathlib import Path

import pytest
from app.database import make_database
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


@pytest.fixture(params=["sqlite", "postgresql"])
def recovery_pair(request, tmp_path):
    if request.param == "sqlite":
        yield ("sqlite:///" + str(tmp_path / "source.db"), "sqlite:///" + str(tmp_path / "restored.db"))
        return
    raw = os.environ.get("TEST_POSTGRES_URL")
    path = os.environ.get("TEST_POSTGRES_URL_FILE")
    if path:
        raw = Path(path).read_text().strip()
    if not raw:
        pytest.skip("Explicit PostgreSQL test connection required")
    url = make_url(raw)
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    names = ["phase7_recovery_" + uuid.uuid4().hex for _ in range(2)]
    try:
        with admin.connect() as c:
            for name in names:
                c.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE template0')
        yield tuple(url.set(database=n).render_as_string(hide_password=False) for n in names)
    finally:
        with admin.connect() as c:
            for name in names:
                c.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.dispose()


@pytest.fixture(params=["sqlite", "postgresql"])
def durable_db(request, tmp_path):
    if request.param == "sqlite":
        engine, sessions = make_database("sqlite:///" + str(tmp_path / "isolated.db"))
        yield engine, sessions
        engine.dispose()
        return
    raw = os.environ.get("TEST_POSTGRES_URL")
    path = os.environ.get("TEST_POSTGRES_URL_FILE")
    if path:
        raw = Path(path).read_text().strip()
    if not raw:
        pytest.skip("Explicit isolated TEST_POSTGRES_URL[_FILE] required for real PostgreSQL integration")
    url = make_url(raw)
    if url.get_backend_name() != "postgresql":
        pytest.fail("PostgreSQL URL required")
    admin = create_engine(url, connect_args={"connect_timeout": 5})
    schema = "phase7_test_" + uuid.uuid4().hex
    with admin.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    selected = url.set(query={**url.query, "options": "-csearch_path=" + schema})
    engine, sessions = make_database(selected.render_as_string(hide_password=False))
    try:
        yield engine, sessions
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()
