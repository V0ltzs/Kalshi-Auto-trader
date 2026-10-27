"""Synthetic research fixtures; never evidence of profitable trades."""

import hashlib
import json
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from app.database import ObservationSettlement, ResearchDecision, SportsRecord
from app.domain import Forecast
from app.kalshi import DataUnavailable
from app.research.archive import EvidenceArchive
from app.research.fees import FEE_DOCUMENT, recorded_fee
from app.research.observation import ObservationService, assess, record_decisions
from app.settlement import SettlementService
from app.sports.types import Game
from sqlalchemy import func, select


@pytest.fixture
def observation(ledger, market):
    market.rules += "\n"
    market.rules_verified = True
    market.market_type = "binary"
    market.game_id, market.outcome_team = "SYNTHETIC-GAME", "PHI"
    market.correlation_groups = ["game:SYNTHETIC-GAME"]
    now = ledger.now()
    forecast = Forecast(
        raw_probability=D(".99"),
        calibrated_probability=D(".97"),
        conservative_probability=D(".96"),
        no_calibrated_probability=D(".02"),
        no_conservative_probability=D(".01"),
        uncertainty=D(".01"),
        data_quality=100,
        validated=True,
        provisional=False,
        basis="independent-sports",
        model_version="SYNTHETIC-ONLY",
        timestamp=now,
        factors=[],
    )
    game = Game(
        game_id=market.game_id,
        league="NFL",
        season=2026,
        game_date=(now + timedelta(hours=1)).date(),
        starts_at=now + timedelta(hours=1),
        home_team="PHI",
        away_team="DAL",
        status="scheduled",
        source="SYNTHETIC-ONLY",
        observed_at=now,
    )
    meta = {"trained_at": (now - timedelta(days=1)).isoformat()}
    service = ObservationService(
        ledger,
        SimpleNamespace(status=lambda: {"models": {}}),
        SimpleNamespace(store=SimpleNamespace(status=lambda: {"feeds": []})),
    )
    return market, forecast, game, meta, service


def test_recording_is_idempotent_immutable_and_never_places_orders(ledger, observation):
    market, forecast, game, meta, service = observation
    before = ledger.portfolio()
    record_decisions(ledger, market, forecast, game, meta)
    record_decisions(ledger, market, forecast, game, meta)
    with ledger.sessions() as s:
        assert s.scalar(select(func.count()).select_from(ResearchDecision)) == 2
    watch = service.watchlist()
    assert watch["total"] == 1 and watch["observation_only"]
    assert watch["items"][0]["model_probability"] == ".97" or D(watch["items"][0]["model_probability"]) == D(
        ".97"
    )
    assert not watch["items"][0]["current_execution_eligible"]
    assert not ledger.history() and ledger.portfolio()["cash"] == before["cash"]
    assert ledger.portfolio()["risk_policy"]["probability_threshold"] == D(".95")


def test_lower_observation_threshold_never_bypasses_trading_probability_floor(ledger, observation):
    market, f, game, meta, service = observation
    f.calibrated_probability, f.conservative_probability = D(".91"), D(".90")
    record_decisions(ledger, market, f, game, meta)
    assert service.watchlist(0.9)["total"] == 1 and service.watchlist(0.95)["total"] == 0
    row = service.watchlist(0.9)["items"][0]
    assert not row["eligible_at_observation"] and "probability" in " ".join(row["reasons"]).lower()
    assert not ledger.history()


def test_latest_low_forecast_cannot_leave_stale_high_watchlist_entry(ledger, observation):
    market, f, game, meta, service = observation
    record_decisions(ledger, market, f, game, meta)
    f = f.model_copy(
        update={"timestamp": f.timestamp + timedelta(seconds=1), "calibrated_probability": D(".7")}
    )
    record_decisions(ledger, market, f, game, meta)
    assert service.watchlist(0.85)["total"] == 0


def test_watchlist_filters_and_unavailable_history(ledger, observation):
    market, f, game, meta, service = observation
    empty = service.report(30)
    assert empty["historical_roi"] is None and empty["historical_net_profit"] is None
    assert not empty["window_elapsed"] and not empty["profitability_supported"]
    ledger.halt()
    record_decisions(ledger, market, f, game, meta)
    assert service.watchlist(league="NBA")["total"] == 0
    assert service.watchlist(search="missing")["total"] == 0
    assert service.watchlist(rejection="risk_halt")["total"] == 1
    report = service.report(7)
    assert report["decisions"] == 2 and report["rejected_decisions"] == 2
    assert not report["window_elapsed"] and ledger.portfolio()["halted"]
    for kwargs in [{"minimum": 0.8}, {"sort": "bad"}, {"limit": 10000}, {"offset": -1}]:
        with pytest.raises(ValueError):
            service.watchlist(**kwargs)
    with pytest.raises(ValueError):
        service.report(1)


def test_existing_risk_and_roi_guards_apply_to_observed_opportunities(ledger, observation):
    market, f, _, _, _ = observation
    f.conservative_probability = D(".95")
    market.yes_ask = D(".96")
    row = assess(market, f, "yes", ledger, ledger.portfolio())
    assert not row["eligible_at_observation"] and any("ROI" in r for r in row["reasons"])
    assert row["recommended_quantity"] == 0


@pytest.mark.parametrize(
    "payout,score,expected,conflicts", [("1", 21, 1, 0), ("0", 21, 0, 2), (".5", 10, 1, 0), (".37", 21, 0, 0)]
)
def test_forward_labels_require_exchange_scores_and_exclude_cancellations(
    ledger, observation, payout, score, expected, conflicts
):
    market, f, game, meta, service = observation
    record_decisions(ledger, market, f, game, meta)
    now = game.starts_at + timedelta(hours=6)
    ledger.now = lambda: now
    game = game.model_copy(
        update={
            "status": "final",
            "home_score": score,
            "away_score": 10,
            "result_available_at": now - timedelta(hours=1),
            "observed_at": now,
        }
    )
    with ledger.sessions.begin() as s:
        s.add(
            SportsRecord(
                key="game:" + game.game_id,
                kind="game",
                league="NFL",
                observed_at=now,
                payload=game.model_dump_json(),
            )
        )
        s.add(
            ObservationSettlement(
                ticker=market.ticker,
                observed_at=now,
                status="verified",
                payload=json.dumps({"yes_value": payout}),
            )
        )
    report = service.report(7)["forward_model_evaluation"]
    assert len(report["models"]) == expected and report["score_conflicts_excluded"] == conflicts
    if expected:
        assert report["models"][0]["predictions"] == 2  # One forecast per team; ranges deduplicate games.
        assert report["models"][0]["probability_ranges"]["unique_games"] == 1


@pytest.mark.parametrize("fault", ["after_start", "future_model", "future_result", "future_settlement"])
def test_forward_evaluation_rejects_future_information(ledger, observation, fault):
    market, f, game, meta, service = observation
    if fault == "after_start":
        f.timestamp = game.starts_at + timedelta(seconds=1)
    if fault == "future_model":
        meta["trained_at"] = (game.starts_at + timedelta(seconds=1)).isoformat()
    record_decisions(ledger, market, f, game, meta)
    now = game.starts_at + timedelta(hours=6)
    ledger.now = lambda: now
    game = game.model_copy(
        update={
            "status": "final",
            "home_score": 21,
            "away_score": 10,
            "result_available_at": now + timedelta(hours=1)
            if fault == "future_result"
            else now - timedelta(hours=1),
            "observed_at": now,
        }
    )
    with ledger.sessions.begin() as s:
        s.add(
            SportsRecord(
                key="game:" + game.game_id,
                kind="game",
                league="NFL",
                observed_at=now,
                payload=game.model_dump_json(),
            )
        )
        s.add(
            ObservationSettlement(
                ticker=market.ticker,
                observed_at=now + timedelta(hours=1) if fault == "future_settlement" else now,
                status="verified",
                payload=json.dumps({"yes_value": "1"}),
            )
        )
    assert service.report(7)["forward_model_evaluation"]["models"] == []


@pytest.mark.parametrize("fault", ["missing", "changed", "future", "expired", "fixture"])
def test_recorded_fee_proof_fails_closed(market, fault):
    market.quote_source, market.fee_type = "kalshi-public-rest", "quadratic"
    market.fee_document_sha256 = FEE_DOCUMENT["sha256"]
    market.fee_document_verified_at = market.observed_at
    if fault == "missing":
        market.fee_document_verified_at = None
    if fault == "changed":
        market.fee_document_sha256 = "0" * 64
    if fault == "future":
        market.fee_document_verified_at += timedelta(seconds=1)
    if fault == "expired":
        market.fee_document_verified_at -= timedelta(hours=1)
    if fault == "fixture":
        market.quote_source = "fixture"
    with pytest.raises(DataUnavailable):
        recorded_fee(market)


def test_current_recorded_fee_does_not_expand_historical_document_coverage(market):
    from app.research.fees import fee_at

    market.quote_source, market.fee_type = "kalshi-public-rest", "quadratic"
    market.fee_document_sha256 = FEE_DOCUMENT["sha256"]
    market.fee_document_verified_at = market.observed_at
    assert recorded_fee(market).effective_from == market.observed_at
    with pytest.raises(DataUnavailable, match="outside"):
        fee_at(market.observed_at, "KXNFLGAME", market.event_ticker, [], [], True)


async def test_observation_settlement_rules_conflict_preserves_halt(ledger, observation, tmp_path):
    market, f, game, meta, _ = observation
    record_decisions(ledger, market, f, game, meta)
    ledger.now = lambda: market.close_time + timedelta(seconds=10)
    row = {
        "ticker": market.ticker,
        "event_ticker": market.event_ticker,
        "status": "finalized",
        "market_type": "binary",
        "notional_value_dollars": "1",
        "result": "yes",
        "settlement_value_dollars": "1",
        "settlement_ts": market.close_time.isoformat(),
        "rules_primary": "DIFFERENT RULES",
        "rules_secondary": "",
    }

    class Client:
        async def get(self, path):
            return {"market": row}

    service = SettlementService(Client(), ledger, SimpleNamespace(evidence=EvidenceArchive(tmp_path)), None)
    with pytest.raises(DataUnavailable, match="conflict"):
        await service.reconcile_observations()
    assert ledger.portfolio()["halted"] and not ledger.history()
    with ledger.sessions() as s:
        assert s.get(ObservationSettlement, market.ticker).status == "conflict"


async def test_pending_observation_markets_cannot_starve_later_settlements(ledger, observation, tmp_path):
    market, f, game, meta, _ = observation
    for i in range(3):
        market.ticker = f"KXNFLGAME-SYNTHETIC-{i}"
        record_decisions(ledger, market, f, game, meta)
    ledger.now = lambda: market.close_time + timedelta(seconds=10)
    calls = []

    class Client:
        async def get(self, path):
            calls.append(path)
            return {"market": {"status": "active"}}

    service = SettlementService(Client(), ledger, SimpleNamespace(evidence=EvidenceArchive(tmp_path)), None)
    for _ in range(4):
        await service.reconcile_observations(limit=1)
    assert len(set(calls)) == 3 and calls[0] == calls[3]
    assert hashlib.sha256(market.rules.encode()).hexdigest()


def test_research_api_is_read_only_and_invalid_filters_fail_closed(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + str(tmp_path / "api.db"),
        research_directory=str(tmp_path / "research"),
        background_workers_enabled=False,
        odds_api_key="",
        sportsdataio_api_key="",
    )
    app = create_app(cfg)
    app.state.paper.halt()
    with TestClient(app) as client:
        before = client.get("/api/portfolio").json()
        for days in [7, 14, 30]:
            response = client.get(f"/api/research/observation?days={days}")
            assert response.status_code == 200 and response.json()["historical_roi"] is None
        for minimum in [0.85, 0.9, 0.95]:
            response = client.get(f"/api/research/watchlist?minimum_probability={minimum}")
            assert response.status_code == 200 and response.json()["observation_only"]
        assert client.get("/api/research/watchlist?minimum_probability=.5").status_code == 422
        assert client.get("/api/research/observation?days=1").status_code == 422
        assert client.post("/api/research/watchlist", json={"enabled": True}).status_code == 405
        after = client.get("/api/portfolio").json()
        assert before["cash"] == after["cash"] and after["halted"]
        assert not client.get("/api/bot").json()["enabled"]


def test_worker_failure_history_survives_successful_retry(ledger, observation):
    from app.config import Settings
    from app.database import Audit
    from app.operations import BotController
    from app.workers import WorkerSuite

    cfg = Settings(_env_file=None)
    controller = BotController(ledger, cfg)
    controller.claim()
    suite = WorkerSuite(controller, None, None, None, None, cfg)
    suite.update("analysis", "retrying", ValueError("SYNTHETIC-SECRET must never persist"))
    suite.update("analysis", "sleeping")
    with ledger.sessions() as s:
        row = s.scalar(select(Audit).where(Audit.action == "worker_failure"))
        assert json.loads(row.detail) == {"worker": "analysis", "error_type": "ValueError"}
    report = observation[-1].report(7)
    assert report["current_worker_failures"] == 0 and report["recorded_worker_failures_in_window"] == 1
    controller.release()
