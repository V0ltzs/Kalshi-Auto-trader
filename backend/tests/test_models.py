from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
from app.config import Settings
from app.domain import Market, utcnow
from app.kalshi import DataUnavailable
from app.ml.features import FEATURES, build_samples
from app.ml.models import load_model, train_models, wilson
from app.ml.service import ForecastService, unavailable_forecast
from app.sports.store import SportsStore
from app.sports.types import Game, canonical_game_id


def game(year, index, home="PHI", away="DAL", home_score=24, away_score=10):
    start = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=index)
    return Game(
        game_id=f"NFL-fixture-{year}-{index}",
        league="NFL",
        season=year,
        game_date=start.date(),
        starts_at=start,
        home_team=home,
        away_team=away,
        home_score=home_score,
        away_score=away_score,
        status="final",
        result_available_at=start + timedelta(hours=6),
        source="synthetic-test-fixture-only",
    )


@pytest.fixture(scope="module")
def trained_fixture(tmp_path_factory):
    folder = tmp_path_factory.mktemp("fixture-models")
    rng = np.random.default_rng(123)
    games = []
    for year in range(2017, 2025):
        for index in range(200):
            home, away = ("PHI", "DAL") if index % 2 == 0 else ("DAL", "PHI")
            strong_wins = rng.random() < 0.85
            winner = "PHI" if strong_wins else "DAL"
            games.append(
                game(year, index, home, away, 28 if home == winner else 10, 28 if away == winner else 10)
            )
    report = train_models(games, "NFL", folder)
    return folder, games, report


def test_results_not_available_before_prediction_and_own_scores_never_leak():
    first = game(2025, 0)
    early = game(2025, 1).model_copy(
        update={
            "starts_at": first.starts_at + timedelta(hours=1),
            "result_available_at": first.starts_at + timedelta(hours=7),
        }
    )
    later = game(2025, 2)
    a = build_samples([first, early, later], "NFL")
    changed = first.model_copy(update={"home_score": 0, "away_score": 50})
    b = build_samples([changed, early, later], "NFL")
    assert np.array_equal(a[2]["x"], b[2]["x"])  # First game's result was still unknown.
    assert not np.array_equal(a[4]["x"], b[4]["x"])  # Once known, scores actually affect predictions.
    assert np.array_equal(a[0]["x"], b[0]["x"]) and a[0]["y"] != b[0]["y"]


def test_temporal_calibration_and_walk_forward_reports(trained_fixture):
    folder, games, report = trained_fixture
    assert len(report["walk_forward"]) == 3
    for fold in report["walk_forward"]:
        assert (
            max(fold["train_seasons"])
            < min(fold["calibration_seasons"])
            < min(fold["uncertainty_seasons"])
            < min(fold["test_seasons"])
        )
        assert fold["games"] == 200 and fold["predictions"] == 400
        assert 0 <= fold["brier"] <= 1 and fold["log_loss"] >= 0 and fold["reliability"]
    model, meta = load_model(folder, "NFL")
    p = model.predict(np.zeros((2, len(FEATURES))))
    assert np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all()
    assert meta["artifact_sha256"] and meta["dataset_sha256"]


def test_low_sample_calibration_does_not_claim_high_confidence(trained_fixture):
    folder, _, _ = trained_fixture
    model, _ = load_model(folder, "NFL")
    model.bounds = [{"low": 0, "high": 1.00001, "effective_games": 4, "lower": 0.97, "upper": 1}]
    assert model.interval(0.99) == (0.0, 1.0, 4)
    low, high = wilson(4, 4)
    assert low < 0.95 and high <= 1


def test_actual_trained_forecasts_are_independent_of_kalshi_prices(ledger, trained_fixture, tmp_path):
    import shutil

    folder, games, _ = trained_fixture
    model_folder = tmp_path / "models"
    model_folder.mkdir()
    for suffix in [".joblib", ".json"]:
        shutil.copy(folder / ("nfl" + suffix), model_folder / ("nfl" + suffix))
    store = SportsStore(ledger.sessions)
    store.save("game", games, "synthetic-test-fixture-only")
    start = utcnow() + timedelta(days=1)
    scheduled = Game(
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
    store.save("game", [scheduled], "fixture")
    service = ForecastService(Settings(research_directory=str(tmp_path)), store)
    ticker = f"KXNFLGAME-{start.strftime('%y%b%d').upper()}DALPHI-PHI"
    m = Market(
        ticker=ticker,
        event_ticker=ticker.rsplit("-", 1)[0],
        league="NFL",
        title="Fixture only",
        rules=f"If Philadelphia wins the Dallas vs Philadelphia Pro Football game originally scheduled for {start.strftime('%b %d, %Y')}, then the market resolves to Yes.",
        market_type="binary",
        notional_value=Decimal(1),
        yes_sub_title="Philadelphia",
        status="active",
        close_time=start + timedelta(hours=6),
        yes_bid=Decimal(".1"),
        yes_ask=Decimal(".2"),
    )
    first = service.forecast(m)
    m.yes_bid, m.yes_ask = Decimal(".95"), Decimal(".99")
    second = service.forecast(m)
    assert first.basis == "independent-sports" and first.calibrated_probability is not None
    assert (
        first.raw_probability == second.raw_probability
        and first.calibrated_probability == second.calibrated_probability
    )
    assert first.provisional and first.data_quality < 90  # Missing current injuries/statistics stays blocked.
    assert m.game_id == scheduled.game_id and len(m.correlation_groups) == 3


def test_model_corruption_is_rejected_before_deserialization(trained_fixture, tmp_path):
    import shutil

    folder, _, _ = trained_fixture
    for suffix in [".joblib", ".json"]:
        shutil.copy(folder / ("nfl" + suffix), tmp_path / ("nfl" + suffix))
    with (tmp_path / "nfl.joblib").open("ab") as file:
        file.write(b"CORRUPTION")
    with pytest.raises(DataUnavailable, match="integrity"):
        load_model(tmp_path, "NFL")


def test_missing_model_has_no_market_price_probability_fallback():
    f = unavailable_forecast("No trained model")
    assert f.basis == "unavailable" and f.conservative_probability == 0 and f.no_conservative_probability == 0
    assert f.calibrated_probability is None and f.provisional and not f.validated


@pytest.mark.parametrize("offset,expected_no", [(-0.01, 0.17), (0.01, 0.18)])
def test_no_probability_uses_opponent_win_bound_instead_of_counting_ties_as_wins(
    ledger, tmp_path, offset, expected_no
):
    from types import SimpleNamespace

    class Model:
        logistic = SimpleNamespace(coef_=np.zeros((1, len(FEATURES))))

        def predict(self, x):
            return np.array([x[0]])

        raw = predict

        def components(self, x):
            return np.full((1, 4), x[0])

        def interval(self, p):
            return p + offset, p + 0.02, 100

    now = utcnow()
    g = game(now.year, 0).model_copy(update={"starts_at": now + timedelta(days=1), "status": "scheduled"})
    service = ForecastService(Settings(research_directory=str(tmp_path)), SportsStore(ledger.sessions))

    def vector(game, team):
        x = np.zeros(len(FEATURES))
        x[0] = 0.80 if team == game.home_team else 0.18
        return x

    service.models["NFL"] = Model()
    service.metadata["NFL"] = {
        "validated": True,
        "model_version": "tie-fixture",
        "walk_forward": [{"last_test_date": now.isoformat()}],
    }
    service.states["NFL"] = SimpleNamespace(vector=vector, last_available={"PHI": now, "DAL": now})
    f = service.for_game(g, g.home_team)
    assert float(f.conservative_probability) == pytest.approx(min(0.8, 0.8 + offset))
    assert float(f.no_conservative_probability) == pytest.approx(expected_no)
    assert float(f.no_calibrated_probability) == pytest.approx(0.18)
    assert float(f.no_conservative_probability) < 0.19
    from app.sports.types import InjuryReport, TeamStatistics

    service.stats["NFL"] = {
        code: TeamStatistics(
            league="NFL",
            team=code,
            season=g.season,
            games=1,
            metrics={"Points": 10, "OpponentPoints": 10},
            source="fixture",
            observed_at=now,
        )
        for code in ["PHI", "DAL"]
    }
    service.injuries["NFL"] = [
        InjuryReport(
            league="NFL",
            team=code,
            player_id=f"{code}-{i}",
            player_name="Fixture player",
            status="Unknown",
            source="fixture",
            observed_at=now,
        )
        for code in ["PHI", "DAL"]
        for i in range(40)
    ]
    f = service.for_game(g, g.home_team)
    assert f.provisional and f.data_quality == 80
    assert any("injury status missing" in reason for reason in f.factors)
    assert not any("Unresolved injuries" in reason for reason in f.factors)
