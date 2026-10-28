from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from app.domain import Forecast, Level, Market
from app.research.archive import EvidenceArchive
from app.research.replay import BookSnapshot, Decision, FeeEvidence, ReplayDataset, Settlement, replay

TIME = datetime(2026, 10, 1, 12, tzinfo=UTC)


@pytest.fixture
def dataset():
    m = Market(
        ticker="KXNFLGAME-FIXTURE-PHI",
        event_ticker="fixture-event",
        league="NFL",
        title="Fixture only",
        rules="Fixture rules",
        status="active",
        close_time=TIME + timedelta(hours=1),
        observed_at=TIME,
        yes_bid=D(".88"),
        yes_ask=D(".90"),
        no_bid=D(".10"),
        no_ask=D(".12"),
        yes_asks=[Level(price=D(".90"), quantity=50)],
        no_asks=[Level(price=D(".12"), quantity=50)],
        fee_verified=True,
        rules_verified=True,
        market_type="binary",
        notional_value=D(1),
        game_id="fixture-game",
        correlation_groups=["game:fixture-game", "team:NFL:PHI:2026-W40"],
    )
    f = Forecast(
        raw_probability=D(".99"),
        calibrated_probability=D(".98"),
        conservative_probability=D(".96"),
        no_conservative_probability=D(".01"),
        uncertainty=D(".02"),
        data_quality=100,
        model_version="synthetic-fixture-only",
        timestamp=TIME,
        validated=True,
        provisional=False,
        factors=[],
    )
    b = BookSnapshot(
        market=m,
        fee=FeeEvidence(
            fee_type="quadratic",
            multiplier=1,
            effective_from=TIME - timedelta(days=1),
            source="Fixture fee document",
            schedule_verified=True,
            event_override_history_complete=True,
        ),
        origin="fixture",
        source="Synthetic unit-test depth",
        evidence_sha256="a" * 64,
    )
    d = Decision(
        decision_id="replay-fixture-1",
        ticker=m.ticker,
        side="yes",
        decided_at=TIME,
        forecast=f,
        features_available_at=TIME,
        model_trained_at=TIME - timedelta(days=2),
        training_results_through=TIME - timedelta(days=3),
        provenance="fixture",
    )
    s = Settlement(
        row={
            "ticker": m.ticker,
            "market_type": "binary",
            "notional_value_dollars": "1",
            "status": "finalized",
            "result": "scalar",
            "settlement_value_dollars": ".5",
            "settlement_ts": (TIME + timedelta(seconds=2)).isoformat(),
        },
        observed_at=TIME + timedelta(seconds=2),
        origin="fixture",
        evidence_sha256="b" * 64,
    )
    return ReplayDataset(books=[b], decisions=[d], settlements=[s])


def test_replay_uses_real_ledger_fees_depth_reserve_and_fractional_settlement(dataset):
    r = replay(dataset, require_actual=False)
    assert r["evidence_mode"] == "fixture-only" and r["fills"] == 1
    t = r["trades"][0]
    assert t["quantity"] == 10 and t["fees"] == D(".07") and t["payout"] == D(5)
    assert D(r["net_profit_after_entry_fees"]) == D("-4.07")
    assert D(r["portfolio"]["cash"]) >= D(r["portfolio"]["reserve"]) == 300
    assert r["portfolio"]["allocation_fraction"] == ".7" or D(r["portfolio"]["allocation_fraction"]) == D(
        ".7"
    )
    assert not r["profitability_supported"] and not r["live_enabled"]


def test_actual_replay_rejects_fixtures_and_has_no_profit_without_trades(dataset):
    r = replay(dataset)
    assert r["fills"] == 0 and r["net_profit_after_entry_fees"] is None
    assert any(
        "Fixture liquidity" in reason for rejection in r["rejections"] for reason in rejection["reasons"]
    )


@pytest.mark.parametrize("field", ["features_available_at", "model_trained_at", "training_results_through"])
def test_lookahead_rejected(dataset, field):
    setattr(dataset.decisions[0], field, TIME + timedelta(seconds=1))
    r = replay(dataset, require_actual=False)
    assert r["fills"] == 0 and "Look-ahead" in r["rejections"][0]["reasons"][0]


def test_candles_and_trade_volume_cannot_supply_missing_depth(dataset):
    dataset.books[0].market.yes_asks = []
    dataset.books[0].market.volume = D(100000)
    r = replay(dataset, require_actual=False)
    assert r["fills"] == 0 and r["net_profit_after_entry_fees"] is None


@pytest.mark.parametrize(
    "fault", ["expired_fee", "future_fee", "unverified_fee", "wrong_price", "stale_quote", "unverified_rules"]
)
def test_bad_execution_evidence_fails_closed(dataset, fault):
    b = dataset.books[0]
    if fault == "expired_fee":
        b.fee.effective_to = TIME
    if fault == "future_fee":
        b.fee.effective_from = TIME + timedelta(seconds=1)
    if fault == "unverified_fee":
        b.fee.event_override_history_complete = False
    if fault == "wrong_price":
        b.market.no_bid = D(".11")
    if fault == "stale_quote":
        b.market.observed_at = TIME - timedelta(seconds=61)
    if fault == "unverified_rules":
        b.market.rules_verified = False
    assert replay(dataset, require_actual=False)["fills"] == 0


def test_missing_settlement_coverage_does_not_report_settled_return(dataset):
    dataset.settlements = []
    r = replay(dataset, require_actual=False)
    assert r["fills"] == 1 and not r["complete_settlement_coverage"]
    assert r["net_profit_after_entry_fees"] is None


def test_latency_uses_latest_observed_book_not_decision_price(dataset):
    b = dataset.books[0].model_copy(deep=True)
    b.market.observed_at = TIME + timedelta(milliseconds=500)
    b.market.yes_ask = D(".97")
    b.market.no_bid = D(".03")
    b.market.yes_asks = [Level(price=D(".97"), quantity=50)]
    dataset.books.append(b)
    assert replay(dataset, require_actual=False)["fills"] == 0  # Lost the net ROI gate during latency.


def test_observed_liquidity_is_not_reused_and_event_exposure_is_shared(dataset):
    dataset.books[0].market.yes_asks[0].quantity = 12
    dataset.settlements = []
    d = dataset.decisions[0]
    dataset.decisions += [d.model_copy(update={"decision_id": f"replay-repeat-{i}"}) for i in range(1, 6)]
    r = replay(dataset, require_actual=False)
    assert sum(t["quantity"] for t in r["trades"]) == 12
    assert D(r["portfolio"]["group_exposures"]["game:fixture-game"]) <= D(r["portfolio"]["equity"]) * D(".03")


def test_evidence_archive_rejects_tampered_payload(tmp_path):
    archive = EvidenceArchive(tmp_path)
    result = archive.save("books", {"actual_depth": []}, "Fixture-only source")
    assert archive.read(result["file"])["payload"] == {"actual_depth": []}
    from pathlib import Path

    Path(result["file"]).write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        archive.read(result["file"])


def test_actual_label_without_archived_data_cannot_fabricate_execution_results(dataset):
    dataset.books[0].origin = "actual"
    dataset.settlements[0].origin = "actual"
    dataset.decisions[0].provenance = "recorded-pregame"
    result = replay(dataset)
    assert result["fills"] == 0 and result["net_profit_after_entry_fees"] is None
    assert any("evidence" in reason for rejected in result["rejections"] for reason in rejected["reasons"])


def test_pre_phase4_archives_remain_readable_with_new_nullable_fields(dataset, tmp_path):
    # Synthetic archive compatibility fixture, never actual-market evidence.
    archive = EvidenceArchive(tmp_path)
    b, d, s = dataset.books[0], dataset.decisions[0], dataset.settlements[0]
    # Actual replay requires finalized identity/rules, independent of schema defaults.
    s.row.update(event_ticker=b.market.event_ticker, rules_primary=b.market.rules, rules_secondary="")
    b.market.rules += "\n"
    market = b.market.model_dump(mode="json")
    market.pop("fee_document_verified_at")
    market.pop("fee_document_sha256")
    b.origin = s.origin = "actual"
    b.evidence_sha256 = archive.save("books", market, "SYNTHETIC-COMPATIBILITY-TEST", TIME)["sha256"]
    old_forecast = d.forecast.model_dump(mode="json")
    old_forecast.pop("no_calibrated_probability")
    d.provenance = "recorded-pregame"
    d.evidence_sha256 = archive.save(
        "decisions",
        {
            "ticker": d.ticker,
            "forecast": old_forecast,
            "model_trained_at": d.model_trained_at.isoformat(),
            "features_available_at": d.features_available_at.isoformat(),
            "training_results_through": d.training_results_through.isoformat(),
        },
        "SYNTHETIC-COMPATIBILITY-TEST",
        TIME,
    )["sha256"]
    s.evidence_sha256 = archive.save("settlements", s.row, "SYNTHETIC-COMPATIBILITY-TEST", s.observed_at)[
        "sha256"
    ]
    assert replay(dataset, archive=archive)["fills"] == 1


def test_replay_daily_drawdown_includes_unrealized_liquidation_losses(dataset):
    base_book, base_decision = dataset.books[0], dataset.decisions[0]
    dataset.books, dataset.decisions, dataset.settlements = [], [], []
    for i in range(8):
        b = base_book.model_copy(deep=True)
        b.market.ticker, b.market.event_ticker, b.market.game_id = f"fixture-{i}", f"event-{i}", f"game-{i}"
        b.market.correlation_groups = [f"game:game-{i}"]
        d = base_decision.model_copy(
            update={"ticker": b.market.ticker, "decision_id": f"drawdown-replay-{i}"}
        )
        loss = b.model_copy(deep=True)
        loss.market.observed_at = TIME + timedelta(seconds=2)
        loss.market.yes_bid = D(".01")
        loss.market.no_ask = D(".99")
        loss.market.no_asks = [Level(price=D(".99"), quantity=50)]
        dataset.books.extend([b, loss])
        dataset.decisions.append(d)
    r = replay(dataset, require_actual=False)
    assert r["fills"] == 8 and r["settled_trades"] == 0
    assert r["portfolio"]["halted"] and D(r["portfolio"]["daily_drawdown_fraction"]) >= D(".05")
    assert D(r["portfolio"]["realized_pnl"]) == 0 and D(r["portfolio"]["unrealized_pnl"]) < -50


def test_depth_stress_reduces_available_quantity_without_changing_recorded_book(dataset):
    original = dataset.model_dump_json()
    result = replay(dataset, require_actual=False, depth_fraction=D(".1"))
    assert result["trades"][0]["quantity"] == 5
    assert dataset.model_dump_json() == original
    assert replay(dataset, require_actual=False, depth_fraction=D(".001"))["fills"] == 0
    with pytest.raises(ValueError):
        replay(dataset, depth_fraction=D("1.1"))


def test_latency_uses_actual_new_price_and_preserves_slippage_and_roi_gates(dataset):
    moved = dataset.books[0].model_copy(deep=True)
    moved.market.observed_at += timedelta(milliseconds=500)
    moved.market.yes_ask, moved.market.no_bid = D(".92"), D(".08")
    moved.market.yes_asks = [Level(price=D(".92"), quantity=50)]
    moved.market.yes_bid, moved.market.no_ask = D(".90"), D(".10")
    moved.market.no_asks = [Level(price=D(".10"), quantity=50)]
    moved.evidence_sha256 = "d" * 64
    dataset.books.append(moved)
    rejected = replay(dataset, require_actual=False, latency_ms=1000)
    assert rejected["fills"] == 0 and any(
        "slippage" in s for r in rejected["rejections"] for s in r["reasons"]
    )
    filled = replay(dataset, require_actual=False, latency_ms=1000, max_slippage=D(".03"))
    assert filled["fills"] == 1 and D(filled["trades"][0]["fills"][0]["price"]) == D(".92")
    assert D(replay(dataset, require_actual=False, latency_ms=0)["trades"][0]["fills"][0]["price"]) == D(
        ".90"
    )
    moved.market.yes_ask, moved.market.no_bid = D(".93"), D(".07")
    moved.market.yes_asks = [Level(price=D(".93"), quantity=50)]
    moved.market.yes_bid, moved.market.no_ask = D(".91"), D(".09")
    moved.market.no_asks = [Level(price=D(".09"), quantity=50)]
    dataset.decisions[0].forecast.conservative_probability = D(".95")
    result = replay(dataset, require_actual=False, max_slippage=D(".03"))
    assert result["fills"] == 0 and any(
        "Net expected ROI below 2%" in s for r in result["rejections"] for s in r["reasons"]
    )


def test_archive_loader_counts_missing_model_provenance_without_backfilling(dataset, tmp_path):
    from app.research.dataset import load_recorded_archive

    archive = EvidenceArchive(tmp_path)
    b, d = dataset.books[0], dataset.decisions[0]
    archive.save("books", b.market.model_dump(mode="json"), "SYNTHETIC-TEST-ONLY", TIME)
    archive.save(
        "decisions",
        {
            "ticker": d.ticker,
            "forecast": d.forecast.model_dump(mode="json"),
            "provenance": "recorded-pregame",
        },
        "SYNTHETIC-TEST-ONLY",
        TIME,
    )
    result, coverage = load_recorded_archive(archive)
    assert not result.decisions and coverage["gaps"]["decisions_without_model_or_feature_provenance"] == 1
    assert not result.books[0].fee.schedule_verified and not coverage["candle_depth_imputed"]
    assert not coverage["model_probabilities_imputed"]


def test_archive_loader_keeps_both_sides_and_original_recorded_probabilities(dataset, tmp_path):
    from app.research.dataset import load_recorded_archive
    from app.research.fees import FEE_DOCUMENT

    archive = EvidenceArchive(tmp_path)
    b, d = dataset.books[0], dataset.decisions[0]
    b.market.quote_source, b.market.fee_type = "kalshi-public-rest", "quadratic"
    b.market.fee_document_verified_at, b.market.fee_document_sha256 = TIME, FEE_DOCUMENT["sha256"]
    book = archive.save("books", b.market.model_dump(mode="json"), "SYNTHETIC-TEST-ONLY", TIME)
    archive.save(
        "decisions",
        {
            "ticker": d.ticker,
            "forecast": d.forecast.model_dump(mode="json"),
            "provenance": "recorded-pregame",
            "book_sha256": book["sha256"],
            "features_available_at": d.features_available_at.isoformat(),
            "model_trained_at": d.model_trained_at.isoformat(),
            "training_results_through": d.training_results_through.isoformat(),
        },
        "SYNTHETIC-TEST-ONLY",
        TIME,
    )
    result, coverage = load_recorded_archive(archive)
    assert {d.side for d in result.decisions} == {"yes", "no"} and not coverage["gaps"]
    assert all(q.forecast.model_dump() == d.forecast.model_dump() for q in result.decisions)
    assert result.books[0].fee.schedule_verified
    path = next((archive.directory / "books").glob("*.json"))
    path.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        load_recorded_archive(archive)
