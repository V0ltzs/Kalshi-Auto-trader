"""Held-out tail diagnostics; never fit a model or confidence gate on test labels."""

import math

import numpy as np
from scipy.stats import beta

TAIL_BINS = [0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 0.99, 1.0]
EVALUATION_VERSION = "game-clustered-tail-v1"


def binomial_interval(wins, count):
    """Exact central 95% interval plus the one-sided 95% lower bound."""
    if not count:
        return {"lower": 0.0, "upper": 1.0, "one_sided_lower": 0.0}
    return {
        "lower": float(beta.ppf(0.025, wins, count - wins + 1)) if wins else 0.0,
        "upper": float(beta.ppf(0.975, wins + 1, count - wins)) if wins < count else 1.0,
        "one_sided_lower": float(beta.ppf(0.05, wins, count - wins + 1)) if wins else 0.0,
    }


def summarize(rows):
    n = len(rows)
    wins = sum(r["outcome"] for r in rows)
    interval = binomial_interval(wins, n)
    groups = {}
    for row in rows:
        groups.setdefault(row["week"], []).append(row)
    bootstrap = None
    if len(groups) >= 10:
        # Resample whole calendar weeks to retain some shared team/schedule shocks.
        blocks = list(groups.values())
        sums = np.array([sum(r["outcome"] - r["probability"] for r in b) for b in blocks])
        sizes = np.array([len(b) for b in blocks])
        picks = np.random.default_rng(42).integers(0, len(blocks), (2000, len(blocks)))
        gaps = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
        bootstrap = [float(x) for x in np.quantile(gaps, [0.025, 0.975])]
    mean = float(np.mean([r["probability"] for r in rows])) if n else None
    rate = wins / n if n else None
    return {
        "games": n,
        "wins": wins,
        "losses": n - wins,
        "mean_probability": mean,
        "observed_win_rate": rate,
        "calibration_gap": rate - mean if n else None,
        "brier": float(np.mean([(r["probability"] - r["outcome"]) ** 2 for r in rows])) if n else None,
        "exact_binomial_95": interval,
        "calendar_week_clusters": len(groups),
        "week_bootstrap_calibration_gap_95": bootstrap,
        "sparse": n < 100 or len(groups) < 10,
        "supports_95_percent_win_rate": n > 0 and interval["one_sided_lower"] >= 0.95,
    }


def tail_evaluation(outcomes, probabilities, samples):
    """Select one highest-probability team per game before using any outcome labels.

    Mirrored home/away rows are not independent bets. Counts are actual unique games,
    not half the number of predictions landing in a tail bin.
    """
    if len(outcomes) != len(probabilities) or len(samples) != len(outcomes):
        raise ValueError("Matching evaluation arrays required")
    selected = {}
    for y, p, sample in zip(outcomes, probabilities, samples, strict=True):
        if y not in (0, 1) or not math.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("Finite binary evaluation data required")
        week = sample["starts_at"].isocalendar()
        row = {
            "game_id": sample["game_id"],
            "team": sample["team"],
            "probability": float(p),
            "outcome": int(y),
            "week": f"{week.year}-W{week.week:02}",
        }
        prior = selected.get(row["game_id"])
        if prior is None or (row["probability"], row["team"]) > (prior["probability"], prior["team"]):
            selected[row["game_id"]] = row
    rows = list(selected.values())
    bins = []
    for low, high in zip(TAIL_BINS[:-1], TAIL_BINS[1:], strict=True):
        subset = [r for r in rows if low <= r["probability"] < high or (high == 1 and r["probability"] == 1)]
        bins.append({"low": low, "high": high, **summarize(subset)})
    return {
        "selection": "One highest-probability team per game; labels are unused in selection",
        "input_predictions": len(samples),
        "unique_games": len(rows),
        "maximum_probability": max((r["probability"] for r in rows), default=None),
        "bins": bins,
        "thresholds": [
            {"minimum_probability": t, **summarize([r for r in rows if r["probability"] >= t])}
            for t in [0.90, 0.95, 0.97, 0.99, 1.0]
        ],
        "limitations": [
            "Binomial intervals assume independent games; recurring teams can violate this assumption",
            "Week bootstrap is unavailable below ten clusters and does not remove all cross-week dependence",
            "Exploratory bins and thresholds are not adjusted for multiple comparisons",
            "Win outcomes exclude ties; these diagnostics are not settlement returns or execution P&L",
        ],
        "perfect_wins_needed_for_one_sided_95_lower_at_95": math.ceil(math.log(0.05) / math.log(0.95)),
    }
