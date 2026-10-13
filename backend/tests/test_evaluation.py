from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from app.ml.evaluation import binomial_interval, tail_evaluation


def samples(n):
    return [
        {
            "game_id": f"g-{i // 2}",
            "team": "home" if i % 2 else "away",
            "starts_at": datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=(i // 2) * 7),
        }
        for i in range(n)
    ]


def test_empty_tail_has_explicit_zero_counts_and_no_accuracy_claim():
    r = tail_evaluation([1, 0], [0.6, 0.4], samples(2))
    assert len(r["bins"]) == 8 and all(b["games"] == 0 for b in r["bins"])
    assert all(b["observed_win_rate"] is None and b["exact_binomial_95"]["lower"] == 0 for b in r["bins"])
    assert not any(b["supports_95_percent_win_rate"] for b in r["thresholds"])


def test_one_mirrored_orientation_per_game_and_probability_one_in_last_bin():
    r = tail_evaluation([1, 0] * 10, [1, 0] * 10, samples(20))
    assert r["unique_games"] == 10 and r["thresholds"][0]["games"] == 10
    assert r["bins"][-1]["wins"] == 10 and r["bins"][-1]["sparse"]
    assert r["bins"][-1]["week_bootstrap_calibration_gap_95"] == [0, 0]


def test_95_percent_claim_needs_more_than_a_handful_of_perfect_games():
    assert binomial_interval(58, 58)["one_sided_lower"] < 0.95
    assert binomial_interval(59, 59)["one_sided_lower"] >= 0.95
    assert binomial_interval(0, 0) == {"lower": 0, "upper": 1, "one_sided_lower": 0}


def test_selection_does_not_use_outcome_labels_and_week_clusters_are_distinct():
    p = [0.91, 0.99] * 12
    r = tail_evaluation([1, 0] * 12, p, samples(24))
    assert r["thresholds"][0]["wins"] == 0 and r["thresholds"][0]["games"] == 12
    assert r["thresholds"][0]["calendar_week_clusters"] == 12
    assert r["bins"][-1]["mean_probability"] == pytest.approx(0.99)


def test_reliability_counts_unique_tail_games_without_halving_single_orientations():
    from app.ml.models import metrics

    r = metrics(np.array([1, 0] * 12), np.array([0.91, 0.09] * 12), samples(24))
    high = next(b for b in r["reliability"] if b["low"] == 0.90)
    assert high["rows"] == high["effective_games"] == 12
    assert r["games"] == 12


@pytest.mark.parametrize("probability", [np.nan, np.inf, -0.01, 1.01])
def test_invalid_probabilities_rejected(probability):
    with pytest.raises(ValueError):
        tail_evaluation([1], [probability], samples(1))
