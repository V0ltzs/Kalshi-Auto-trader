"""Explicit isolated SQLite/PostgreSQL test schemas. Synthetic financial fixtures only."""

import os
import uuid
from pathlib import Path

import pytest
from app.database import make_database
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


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
