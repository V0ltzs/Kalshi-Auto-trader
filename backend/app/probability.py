"""Explainable utilities; no trained sports model is bundled or claimed."""

from decimal import Decimal
from math import isfinite

from .domain import Forecast


def elo_probability(home_rating: float, away_rating: float, home_advantage: float = 0) -> float:
    return 1 / (1 + 10 ** ((away_rating - home_rating - home_advantage) / 400))


def devig(decimal_odds: list[float]) -> list[float]:
    if len(decimal_odds) < 2 or any(not isfinite(x) or x <= 1 for x in decimal_odds):
        raise ValueError("complete mutually exclusive outcome odds must exceed one")
    implied = [1 / x for x in decimal_odds]
    return [x / sum(implied) for x in implied]


def american_to_decimal(odds: int) -> float:
    if abs(odds) < 100:
        raise ValueError("invalid American odds")
    return 1 + (odds / 100 if odds > 0 else 100 / abs(odds))


def beta_forecast(wins: int, losses: int, seed: int = 0) -> dict:
    if wins < 0 or losses < 0:
        raise ValueError("counts must be nonnegative")
    import numpy as np

    draws = np.random.default_rng(seed).beta(wins + 1, losses + 1, 10000)
    return {"mean": (wins + 1) / (wins + losses + 2), "lower_95": float(np.quantile(draws, 0.05))}


def calibration_metrics(outcomes: list[int], probabilities: list[float]) -> dict:
    if len(outcomes) != len(probabilities) or not outcomes or any(x not in (0, 1) for x in outcomes):
        raise ValueError("matching nonempty binary outcomes required")
    if any(not isfinite(p) or not 0 <= p <= 1 for p in probabilities):
        raise ValueError("invalid probabilities")
    from sklearn.metrics import brier_score_loss, log_loss

    return {
        "count": len(outcomes),
        "brier": float(brier_score_loss(outcomes, probabilities)),
        "log_loss": float(log_loss(outcomes, probabilities, labels=[0, 1])),
    }


def provisional_consensus(bid: Decimal | None, ask: Decimal | None) -> Forecast:
    p = (bid + ask) / 2 if bid is not None and ask is not None and bid <= ask else Decimal("0.5")
    uncertainty = Decimal("0.15")
    return Forecast(
        raw_probability=p,
        conservative_probability=max(Decimal(0), p - uncertainty),
        uncertainty=uncertainty,
        data_quality=30,
        model_version="market-midpoint-provisional-v1",
        factors=[
            "Market midpoint only; not an independent sports prediction",
            "No trained model, injuries, team statistics, or calibration evidence",
            "15 percentage-point haircut is a heuristic, not a confidence interval",
        ],
    )
