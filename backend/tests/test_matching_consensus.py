from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.config import Settings
from app.domain import utcnow
from app.kalshi import DataUnavailable, parse_market, settlement_value
from app.ml.service import ForecastService, winner_rules_verified
from app.sports.consensus import sportsbook_consensus
from app.sports.store import SportsStore
from app.sports.types import Game, OddsQuote, canonical_game_id


@pytest.fixture
def game():
    start = utcnow() + timedelta(days=1)
    return Game(
        game_id=canonical_game_id("NFL", start.date(), "DAL", "PHI"),
        league="NFL",
        season=start.year,
        game_date=start.date(),
        starts_at=start,
        home_team="PHI",
        away_team="DAL",
        status="scheduled",
        source="fixture",
    )


def winner_market(market, game):
    m = market.model_copy(deep=True)
    m.ticker = f"KXNFLGAME-{game.starts_at.strftime('%y%b%d').upper()}DALPHI-PHI"
    m.event_ticker = m.ticker.rsplit("-", 1)[0]
    m.market_type, m.notional_value, m.yes_sub_title = "binary", D(1), "Philadelphia"
    m.outcome_team = "PHI"
    m.rules = f"If Philadelphia wins the DAL Cowboys vs PHI Eagles Pro Football game originally scheduled for {game.starts_at.strftime('%b %d, %Y')}, then the market resolves to Yes.\nTie resolves to $0.50."
    return m


def test_matching_checks_subject_opponents_rules_and_duplicate_schedule(ledger, market, game, tmp_path):
    m = winner_market(market, game)
    store = SportsStore(ledger.sessions)
    store.save("game", [game], "fixture")
    f = ForecastService(Settings(research_directory=str(tmp_path)), store)
    assert f.match(m).game_id == game.game_id and winner_rules_verified(m, game)
    wrong = m.model_copy(update={"yes_sub_title": "Dallas"})
    assert not winner_rules_verified(wrong, game)
    wrong = m.model_copy(update={"rules": m.rules.replace("DAL Cowboys", "BUF Bills")})
    assert not winner_rules_verified(wrong, game)
    wrong = m.model_copy(update={"rules": m.rules.replace("wins the", "wins the first half of the")})
    assert not winner_rules_verified(wrong, game)
    f.by_day[("NFL", game.game_date)].append(game.model_copy(update={"game_id": "duplicate"}))
    assert f.match(m) is None


@pytest.mark.parametrize("result,value", [("yes", "1"), ("no", "0"), ("scalar", ".5"), ("scalar", ".37")])
def test_exchange_settlement_values_include_ties_and_fair_price(result, value):
    row = {
        "ticker": "test",
        "status": "finalized",
        "market_type": "binary",
        "notional_value_dollars": "1",
        "result": result,
        "settlement_value_dollars": value,
        "settlement_ts": utcnow().isoformat(),
    }
    assert settlement_value(row, "test") == D(value)


@pytest.mark.parametrize(
    "fault",
    [
        "wrong_ticker",
        "determined",
        "scalar_market",
        "missing_value",
        "conflicting_result",
        "missing_time",
        "future_time",
    ],
)
def test_unverified_settlement_fails_closed(fault):
    row = {
        "ticker": "test",
        "status": "finalized",
        "market_type": "binary",
        "notional_value_dollars": "1",
        "result": "yes",
        "settlement_value_dollars": "1",
        "settlement_ts": utcnow().isoformat(),
    }
    if fault == "wrong_ticker":
        row["ticker"] = "wrong"
    if fault == "determined":
        row["status"] = "determined"
    if fault == "scalar_market":
        row["market_type"] = "scalar"
    if fault == "missing_value":
        row.pop("settlement_value_dollars")
    if fault == "conflicting_result":
        row["settlement_value_dollars"] = ".5"
    if fault == "missing_time":
        row.pop("settlement_ts")
    if fault == "future_time":
        row["settlement_ts"] = (utcnow() + timedelta(seconds=10)).isoformat()
    with pytest.raises(DataUnavailable):
        settlement_value(row, "test")


def quote(game, book="book1", home=1.8, away=2.1, draw=None):
    return OddsQuote(
        league="NFL",
        event_id="licensed-event",
        starts_at=game.starts_at,
        home_team="PHI",
        away_team="DAL",
        bookmaker=book,
        home_decimal=home,
        away_decimal=away,
        draw_decimal=draw,
        updated_at=utcnow(),
    )


def test_consensus_devigs_each_book_deduplicates_and_keeps_draw_markets_separate(game):
    quotes = [quote(game, b) for b in ["a", "b", "c", "a"]] + [quote(game, "d", draw=20)]
    r = sportsbook_consensus(game, quotes)
    assert r["available"] and r["groups"][0]["bookmaker_count"] == 3
    assert r["groups"][0]["home_probability"] == pytest.approx(2.1 / 3.9)
    assert r["groups"][1]["bookmaker_count"] == 1 and r["groups"][1]["draw_probability"] > 0
    assert not r["groups"][0]["settlement_equivalence_verified"] and not r["used_in_model_or_eligibility"]


def test_consensus_rejects_stale_future_mismatched_and_unlicensed_quotes(game):
    q = quote(game)
    rows = [
        q.model_copy(update={"updated_at": utcnow() - timedelta(seconds=301)}),
        q.model_copy(update={"observed_at": utcnow() + timedelta(seconds=1)}),
        q.model_copy(update={"away_team": "BUF"}),
        q.model_copy(update={"source": "unauthorized"}),
    ]
    r = sportsbook_consensus(game, rows)
    assert not r["available"] and not r["groups"]
    assert r["rejected"] == {"wrong_game": 1, "stale_or_future": 2, "unauthorized_source": 1}


def test_consensus_conflicting_event_identifiers_fail_closed(game):
    rows = [quote(game, "a"), quote(game, "b").model_copy(update={"event_id": "another-event"})]
    assert sportsbook_consensus(game, rows)["reason"] == "Conflicting licensed event identifiers"


def test_partial_settlement_on_no_side_is_complementary_and_idempotent(ledger, market, forecast):
    from app.domain import PaperOrderRequest

    trade = ledger.fill(
        PaperOrderRequest(
            request_id="no-partial-settle",
            ticker=market.ticker,
            side="no",
            quantity=2,
            limit_price=D(".52"),
            acknowledge_provisional=True,
        ),
        market,
        forecast,
    )
    settled = ledger.settle_value(trade["request_id"], D(".37"))
    assert settled["payout"] == D("1.26")
    assert ledger.settle_value(trade["request_id"], D(".37"))["payout"] == D("1.26")


def test_scalar_and_non_dollar_contracts_are_not_priced_as_binary():
    from test_kalshi import row

    r = row()
    r["market_type"] = "scalar"
    with pytest.raises(DataUnavailable):
        parse_market(r)
    r["market_type"] = "binary"
    r["notional_value_dollars"] = "10"
    with pytest.raises(DataUnavailable):
        parse_market(r)
