"""Chronological training/calibration/uncertainty/test partitions, with expanding walk-forward folds."""

import hashlib
import json
import math
import threading
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from xgboost import XGBClassifier

from ..domain import utcnow
from ..kalshi import DataUnavailable
from .features import FEATURES, VERSION, build_samples

BINS = [0, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 1.000001]
LOCK = threading.Lock()


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def wilson(wins, count, z=1.645):
    if count <= 0:
        return 0.0, 1.0
    p = wins / count
    den = 1 + z * z / count
    center = (p + z * z / (2 * count)) / den
    half = z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / den
    return max(0, center - half), min(1, center + half)


class WinEnsemble:
    def __init__(self):
        self.logistic = LogisticRegression(C=0.5, max_iter=1000, random_state=42)
        self.boosted = XGBClassifier(
            n_estimators=90,
            max_depth=3,
            learning_rate=0.05,
            min_child_weight=10,
            subsample=0.9,
            colsample_bytree=0.9,
            random_state=42,
            n_jobs=2,
            device="cpu",
            tree_method="hist",
        )
        self.calibrator = LogisticRegression(C=1, max_iter=1000, random_state=42)
        self.bounds = []
        self.metadata = {}

    def components(self, x):
        x = np.atleast_2d(x)
        elo = 1 / (1 + 10 ** (-x[:, 0] - 0.15 * x[:, 6]))
        # Matchup strength from Beta(2,2) posterior win/loss odds; Elo handles opponent strength.
        bayes = 1 / (1 + np.exp(-x[:, 8] - 0.16 * x[:, 6]))
        return np.column_stack(
            [elo, self.logistic.predict_proba(x)[:, 1], self.boosted.predict_proba(x)[:, 1], bayes]
        )

    def raw(self, x):
        return self.components(x) @ np.array([0.2, 0.45, 0.25, 0.10])

    def predict(self, x):
        return self.calibrator.predict_proba(logit(self.raw(x)).reshape(-1, 1))[:, 1]

    def interval(self, p):
        for row in self.bounds:
            if row["low"] <= p < row["high"]:
                if row["effective_games"] < 30:
                    return 0.0, 1.0, row["effective_games"]
                return min(p, row["lower"]), max(p, row["upper"]), row["effective_games"]
        return 0.0, 1.0, 0


def reliability(y, p):
    result = []
    for low, high in zip(BINS[:-1], BINS[1:], strict=True):
        mask = (p >= low) & (p < high)
        if not mask.any():
            continue
        result.append(
            {
                "low": low,
                "high": min(high, 1.0),
                "rows": int(mask.sum()),
                "effective_games": float(mask.sum() / 2),
                "mean_probability": float(p[mask].mean()),
                "observed_win_rate": float(y[mask].mean()),
            }
        )
    return result


def metrics(y, p):
    bins = reliability(y, p)
    ece = sum(row["rows"] * abs(row["mean_probability"] - row["observed_win_rate"]) for row in bins) / len(y)
    return {
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "expected_calibration_error": float(ece),
        "predictions": len(y),
        "games": len(y) // 2,
        "reliability": bins,
    }


def arrays(samples, seasons):
    rows = [s for s in samples if s["season"] in seasons]
    if not rows:
        raise DataUnavailable("Empty chronological model partition")
    return np.array([s["x"] for s in rows]), np.array([s["y"] for s in rows]), rows


def fit_fold(samples, season_order, test_index):
    train = season_order[: test_index - 2]
    cal = [season_order[test_index - 2]]
    unc = [season_order[test_index - 1]]
    test = [season_order[test_index]]
    xt, yt, rt = arrays(samples, train)
    xc, yc, rc = arrays(samples, cal)
    xu, yu, ru = arrays(samples, unc)
    xe, ye, re = arrays(samples, test)
    if (
        max(r["starts_at"] for r in rt) >= min(r["starts_at"] for r in rc)
        or max(r["starts_at"] for r in rc) >= min(r["starts_at"] for r in ru)
        or max(r["starts_at"] for r in ru) >= min(r["starts_at"] for r in re)
    ):
        raise DataUnavailable("Chronological partition overlap rejected")
    model = WinEnsemble()
    model.logistic.fit(xt, yt)
    model.boosted.fit(xt, yt)
    model.calibrator.fit(logit(model.raw(xc)).reshape(-1, 1), yc)
    pu = model.predict(xu)
    rng = np.random.default_rng(42)
    for row in reliability(yu, pu):
        n = row["effective_games"]
        wins = row["observed_win_rate"] * n
        low, high = wilson(wins, n)
        draws = rng.beta(wins + 1, n - wins + 1, 4000)
        row.update(
            lower=min(low, float(np.quantile(draws, 0.05))), upper=max(high, float(np.quantile(draws, 0.95)))
        )
        model.bounds.append(row)
    p = model.predict(xe)
    report = metrics(ye, p)
    home_rate = yt[xt[:, 6] > 0].mean() if (xt[:, 6] > 0).any() else 0.5
    away_rate = yt[xt[:, 6] < 0].mean() if (xt[:, 6] < 0).any() else 0.5
    baseline = np.where(xe[:, 6] > 0, home_rate, away_rate)
    report["baseline"] = metrics(ye, baseline)
    report.update(
        train_seasons=train,
        calibration_seasons=cal,
        uncertainty_seasons=unc,
        test_seasons=test,
        first_test_date=min(r["starts_at"] for r in re).isoformat(),
        last_test_date=max(r["starts_at"] for r in re).isoformat(),
    )
    eligible = [i for i, v in enumerate(p) if model.interval(v)[0] >= 0.95]
    report["high_confidence"] = {
        "qualified_predictions": len(eligible),
        "wins": int(ye[eligible].sum()) if eligible else 0,
        "win_rate": float(ye[eligible].mean()) if eligible else None,
    }
    return model, report


def train_models(games, league, directory: Path, folds=3):
    with LOCK:
        samples = build_samples(games, league)
        counts = {
            year: len({s["game_id"] for s in samples if s["season"] == year})
            for year in {s["season"] for s in samples}
        }
        minimum = 200 if league == "NFL" else 800
        years = sorted(y for y, n in counts.items() if n >= minimum)
        if len(years) < 6:
            raise DataUnavailable("At least six sufficiently complete seasons required")
        reports = []
        model = None
        for index in range(max(3, len(years) - folds), len(years)):
            model, report = fit_fold(samples, years, index)
            reports.append(report)
        last = reports[-1]
        validated = (
            last["games"] >= minimum
            and last["brier"] < last["baseline"]["brier"]
            and last["log_loss"] < last["baseline"]["log_loss"]
            and last["expected_calibration_error"] <= 0.08
        )
        fingerprint = hashlib.sha256(
            json.dumps(
                [
                    (g.game_id, g.home_score, g.away_score)
                    for g in sorted(games, key=lambda g: g.game_id)
                    if g.status == "final"
                ]
            ).encode()
        ).hexdigest()
        meta = {
            "league": league,
            "feature_version": VERSION,
            "features": FEATURES,
            "model_version": f"{league.lower()}-{VERSION}-{utcnow().strftime('%Y%m%dT%H%M%S')}-{fingerprint[:12]}",
            "trained_at": utcnow().isoformat(),
            "dataset_sha256": fingerprint,
            "walk_forward": reports,
            "validated": bool(validated),
            "validation_policy": "Chronological holdout >=200 NFL/800 NBA games, Brier/log loss better than training-prior baseline, ECE <=0.08. High-confidence probabilities additionally require independent uncertainty-bin evidence.",
            "training_results_through": max(g.game_date for g in games if g.status == "final").isoformat(),
            "known_limits": [
                "Retrospective score archives; availability imputed conservatively, not archived live snapshots",
                "Injury, weather, roster, and advanced-stat features are not trained without point-in-time historical coverage",
                "No exchange prices or sportsbook odds used; future current-data completeness is checked separately",
            ],
        }
        model.metadata = meta
        directory.mkdir(parents=True, exist_ok=True)
        artifact = directory / f"{league.lower()}.joblib"
        temp = artifact.with_suffix(".tmp")
        joblib.dump(model, temp)
        temp.replace(artifact)
        meta["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        artifact.with_suffix(".json").write_text(json.dumps(meta, indent=2))
        # Retain exact trained versions so recorded predictions can be traced after a retrain.
        versioned = directory / meta["model_version"]
        versioned.with_suffix(".joblib").write_bytes(artifact.read_bytes())
        versioned.with_suffix(".json").write_text(json.dumps(meta, indent=2))
        return meta


def load_model(directory: Path, league):
    if league not in ("NFL", "NBA"):
        raise DataUnavailable("Unsupported model league")
    path = directory / f"{league.lower()}.joblib"
    try:
        meta = json.loads(path.with_suffix(".json").read_text())
    except (OSError, ValueError):
        raise DataUnavailable("Trained model unavailable") from None
    if meta.get("feature_version") != VERSION or hashlib.sha256(path.read_bytes()).hexdigest() != meta.get(
        "artifact_sha256"
    ):
        raise DataUnavailable("Model artifact integrity/version check failed")
    return joblib.load(path), meta
