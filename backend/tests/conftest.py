from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.database import make_database
from app.domain import Level, Market, utcnow
from app.paper import PaperEngine
from app.probability import provisional_consensus

pytest_plugins = ["phase7_helpers"]


@pytest.fixture
def market():
    return Market(
        ticker="KXNFLGAME-TEST-HOME",
        event_ticker="GAME-1",
        league="NFL",
        title="Home wins",
        rules="Home team must win",
        status="active",
        close_time=utcnow() + timedelta(days=1),
        yes_bid=D(".48"),
        yes_ask=D(".50"),
        no_bid=D(".50"),
        no_ask=D(".52"),
        yes_asks=[Level(price=D(".50"), quantity=1000)],
        no_asks=[Level(price=D(".52"), quantity=1000)],
        fee_verified=True,
    )


@pytest.fixture
def forecast(market):
    return provisional_consensus(market.yes_bid, market.yes_ask)


@pytest.fixture
def ledger(tmp_path):
    engine, sessions = make_database("sqlite:///" + str(tmp_path / "paper.db"))
    paper = PaperEngine(engine, sessions, D(1000))
    yield paper
    engine.dispose()
