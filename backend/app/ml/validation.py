"""Nested chronological model comparison. Test labels never select a model family."""

import copy
import hashlib
import importlib.metadata
import json
import math
import platform
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from scipy.stats import beta
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from ..domain import utcnow
from ..kalshi import DataUnavailable
from .evaluation import research_evaluation, tail_evaluation
from .features import ADVANCED_FEATURES, ADVANCED_VERSION, build_samples
from .models import LOCK, WinEnsemble, arrays, logit, metrics

FAMILIES = ["home_prior", "elo", "logistic", "hist_gradient", "xgboost", "legacy_ensemble", "ensemble"]
UNCERTAINTY_BINS = [0, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95, 1.0]
TRAINING_VERSION = "nested-walk-forward-v1"


class ResearchModel(WinEnsemble):
    def __init__(self):
        super().__init__()
        self.histogram = HistGradientBoostingClassifier(
            max_iter=100, max_leaf_nodes=7, l2_regularization=10, random_state=42
        )
        self.family = "ensemble"
        self.legacy = WinEnsemble()
        self.home_prior = self.away_prior = 0.5

    def components(self, x):
        x = np.atleast_2d(x)
        if self.family == "legacy_ensemble":
            return self.legacy.components(x[:, :9])
        return np.column_stack([super().components(x), self.histogram.predict_proba(x)[:, 1]])

    def raw(self, x):
        x = np.atleast_2d(x)
        if self.family == "home_prior":
            return np.where(x[:, 6] > 0, self.home_prior, np.where(x[:, 6] < 0, self.away_prior, 0.5))
        if self.family == "legacy_ensemble":
            return self.legacy.raw(x[:, :9])
        c = self.components(x)
        if self.family == "ensemble":
            return c[:, :4] @ np.array([0.2, 0.45, 0.25, 0.1])
        return c[:, {"elo": 0, "logistic": 1, "xgboost": 2, "hist_gradient": 4}[self.family]]


def fit_candidates(samples, train, calibration):
    xt, yt, rt = arrays(samples, train)
    xc, yc, rc = arrays(samples, calibration)
    if max(r["label_available_at"] for r in rt) >= min(r["starts_at"] for r in rc):
        raise DataUnavailable("Chronological train/calibration overlap")
    backbone = ResearchModel()
    backbone.logistic.fit(xt, yt)
    backbone.boosted.fit(xt, yt)
    backbone.histogram.fit(xt, yt)
    backbone.legacy.logistic.fit(xt[:, :9], yt)
    backbone.legacy.boosted.fit(xt[:, :9], yt)
    backbone.home_prior = float(yt[xt[:, 6] > 0].mean()) if (xt[:, 6] > 0).any() else 0.5
    backbone.away_prior = float(yt[xt[:, 6] < 0].mean()) if (xt[:, 6] < 0).any() else 0.5
    models = {}
    for family in FAMILIES:
        model = copy.copy(backbone)
        model.family, model.bounds = family, []
        model.calibrator = LogisticRegression(C=1, max_iter=1000, random_state=42)
        model.calibrator.fit(logit(model.raw(xc)).reshape(-1, 1), yc)
        models[family] = model
    return models


def evaluate(y, p, rows):
    report = metrics(y, p, rows)
    report["accuracy"] = float(np.mean((p >= 0.5) == y))
    report["accuracy_definition"] = "Binary strict team-win classification; both team rows, ties are nonwins"
    weeks = {}
    for i, row in enumerate(rows):
        key = row["starts_at"].isocalendar()[:2]
        weeks.setdefault(key, []).append(float((p[i] - y[i]) ** 2))
    groups = list(weeks.values())
    if len(groups) >= 10:
        sums, sizes = np.array([sum(g) for g in groups]), np.array([len(g) for g in groups])
        picks = np.random.default_rng(42).integers(0, len(groups), (1000, len(groups)))
        draws = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
        report["week_bootstrap_brier_95"] = np.quantile(draws, [0.025, 0.975]).tolist()
        report["selection_standard_error"] = float(np.std(draws))
    else:
        report["week_bootstrap_brier_95"] = None
        report["selection_standard_error"] = float(np.std((p - y) ** 2) / math.sqrt(max(1, report["games"])))
    return report


def select_family(reports):
    best = min(FAMILIES, key=lambda family: (reports[family]["brier"], reports[family]["log_loss"]))
    ceiling = reports[best]["brier"] + reports[best]["selection_standard_error"]
    # Prespecified complexity order. A near-tie favors the simpler model.
    return next(f for f in FAMILIES if reports[f]["brier"] <= ceiling)


def uncertainty_bounds(model, samples, seasons):
    x, y, rows = arrays(samples, seasons)
    p = model.predict(x)
    evaluation = research_evaluation(y, p, rows)
    model.bounds = []
    alpha = 0.05 / (len(UNCERTAINTY_BINS) - 1)
    for left, right in zip(UNCERTAINTY_BINS[:-1], UNCERTAINTY_BINS[1:], strict=True):
        selected = {}
        for i, r in enumerate(rows):
            if left <= p[i] < right or right == 1 and p[i] == 1:
                old = selected.get(r["game_id"])
                if old is None or (p[i], r["team"]) > (p[old], rows[old]["team"]):
                    selected[r["game_id"]] = i
        indices = list(selected.values())
        n, wins = len(indices), int(y[indices].sum()) if indices else 0
        weeks = {}
        for i in indices:
            weeks.setdefault(rows[i]["starts_at"].isocalendar()[:2], []).append(int(y[i]))
        low = float(beta.ppf(alpha, wins, n - wins + 1)) if wins else 0.0
        high = float(beta.ppf(1 - alpha, wins + 1, n - wins)) if wins < n else 1.0
        qualified = n >= 100 and len(weeks) >= 10
        if qualified:
            blocks = list(weeks.values())
            picks = np.random.default_rng(42).integers(0, len(blocks), (2000, len(blocks)))
            sums, sizes = np.array([sum(b) for b in blocks]), np.array([len(b) for b in blocks])
            draws = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
            low, high = (
                min(low, float(np.quantile(draws, alpha))),
                max(high, float(np.quantile(draws, 1 - alpha))),
            )
        model.bounds.append(
            {
                "low": left,
                "high": right + 1e-6 if right == 1 else right,
                "effective_games": n,
                "lower": low if qualified else 0.0,
                "upper": high if qualified else 1.0,
                "minimum_unique_games": 100,
                "calendar_week_clusters": len(weeks),
                "method": "Bonferroni exact bounds across 13 bins, at most one target/game/bin; widened by week bootstrap; cross-week dependence remains",
            }
        )
    return evaluation


def prediction_diagnostics(model, x, y, rows):
    p = model.predict(x)
    lower = np.maximum(0, np.array([model.interval(v)[0] for v in p]) - np.std(model.components(x), axis=1))
    return (
        {
            **evaluate(y, p, rows),
            "probability_ranges": research_evaluation(y, p, rows),
            "high_probability": {
                "raw": tail_evaluation(y, model.raw(x), rows),
                "calibrated": tail_evaluation(y, p, rows),
                "conservative": tail_evaluation(y, lower, rows),
            },
            "high_confidence": {
                "qualified_predictions": int((lower >= 0.95).sum()),
                "wins": int(y[lower >= 0.95].sum()),
                "win_rate": float(y[lower >= 0.95].mean()) if (lower >= 0.95).any() else None,
            },
        },
        p,
        lower,
    )


def promotion_test(outcomes, candidate, baseline, rows):
    groups = {}
    for y, a, b, row in zip(outcomes, candidate, baseline, rows, strict=True):
        groups.setdefault(row["starts_at"].isocalendar()[:2], []).append(float((a - y) ** 2 - (b - y) ** 2))
    blocks = list(groups.values())
    interval = None
    if len(blocks) >= 10:
        sums, sizes = np.array([sum(b) for b in blocks]), np.array([len(b) for b in blocks])
        picks = np.random.default_rng(42).integers(0, len(blocks), (4000, len(blocks)))
        interval = np.quantile(sums[picks].sum(axis=1) / sizes[picks].sum(axis=1), [0.025, 0.975]).tolist()
    a, b = evaluate(outcomes, candidate, rows), evaluate(outcomes, baseline, rows)
    accepted = bool(interval and interval[1] < 0 and a["log_loss"] < b["log_loss"])
    return {
        "candidate_promoted": accepted,
        "paired_week_bootstrap_brier_difference_95": interval,
        "candidate_metrics": a,
        "legacy_metrics": b,
        "policy": "Retain the established legacy ensemble unless the nested candidate improves log loss and the upper paired-week Brier difference bound is below zero",
        "interpretation": "Comparison holdouts are used for promotion; they are not a new untouched test of the promoted choice. Future forward observation remains necessary.",
    }


def train_validated(games, league, directory: Path, folds=3, as_of=None, provenance=None):
    """Explicit offline command only; never called by a background worker."""
    as_of = as_of or utcnow()
    if league not in {"NFL", "NBA"} or as_of.tzinfo is None or not 1 <= folds <= 3:
        raise DataUnavailable("NFL/NBA, aware as_of and one to three folds required")
    usable = [
        g
        for g in games
        if g.league == league
        and g.status == "final"
        and g.result_available_at <= as_of
        and g.starts_at < as_of
    ]
    samples = build_samples(usable, league, advanced=True)
    minimum = 200 if league == "NFL" else 800
    years = sorted(
        s
        for s in {r["season"] for r in samples}
        if len({r["game_id"] for r in samples if r["season"] == s}) >= minimum
    )
    if len(years) < 8:
        raise DataUnavailable(
            "Eight sufficiently complete seasons required for nested selection/calibration/uncertainty/test"
        )
    directory.mkdir(parents=True, exist_ok=True)
    input_text = "".join(g.model_dump_json() + "\n" for g in sorted(usable, key=lambda g: g.game_id))
    dataset_sha = hashlib.sha256(input_text.encode()).hexdigest()
    config = {
        "training_version": TRAINING_VERSION,
        "feature_version": ADVANCED_VERSION,
        "features": ADVANCED_FEATURES,
        "families": FAMILIES,
        "seed": 42,
        "folds": folds,
        "minimum_season_games": minimum,
        "as_of": as_of.isoformat(),
        "selection": "Inner chronological calibration + validation; one-standard-error Brier rule, fixed complexity order",
        "promotion": "Require paired-week Brier improvement at 95% and lower log loss versus the established legacy ensemble; otherwise retain legacy",
        "uncertainty": "Separate later season; one target/game/bin, >=100 games and >=10 week clusters; 13-bin Bonferroni exact bounds widened by week bootstrap",
        "hyperparameters": {
            "logistic_C": 0.5,
            "xgboost_estimators": 90,
            "xgboost_depth": 3,
            "xgboost_learning_rate": 0.05,
            "hist_iter": 100,
            "hist_leaf_nodes": 7,
            "hist_l2": 10,
            "calibrator_C": 1,
        },
    }
    config_sha = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    reports, predictions, legacy_reports, legacy_predictions = [], [], [], []
    with LOCK, threadpool_limits(limits=2):
        for i in range(max(5, len(years) - folds), len(years)):
            inner_train, inner_cal, inner_select = years[: i - 4], [years[i - 4]], [years[i - 3]]
            inner = fit_candidates(samples, inner_train, inner_cal)
            xv, yv, rv = arrays(samples, inner_select)
            inner_reports = {f: evaluate(yv, m.predict(xv), rv) for f, m in inner.items()}
            chosen = select_family(inner_reports)
            train, cal, unc, test = years[: i - 2], [years[i - 2]], [years[i - 1]], [years[i]]
            candidates = fit_candidates(samples, train, cal)
            model = candidates[chosen]
            uncertainty = uncertainty_bounds(model, samples, unc)
            xe, ye, re = arrays(samples, test)
            candidate_reports = {f: evaluate(ye, m.predict(xe), re) for f, m in candidates.items()}
            p = model.predict(xe)
            lower = np.maximum(
                0, np.array([model.interval(v)[0] for v in p]) - np.std(model.components(xe), axis=1)
            )
            report = {
                **candidate_reports[chosen],
                "selected_family": chosen,
                "train_seasons": train,
                "calibration_seasons": cal,
                "uncertainty_seasons": unc,
                "test_seasons": test,
                "first_test_date": min(r["starts_at"] for r in re).isoformat(),
                "last_test_date": max(r["starts_at"] for r in re).isoformat(),
                "inner_selection": {
                    "train_seasons": inner_train,
                    "calibration_seasons": inner_cal,
                    "validation_seasons": inner_select,
                    "candidate_metrics": inner_reports,
                    "selected_before_test_labels": True,
                },
                "candidates": candidate_reports,
                "baseline": candidate_reports["home_prior"],
                "probability_ranges": research_evaluation(ye, p, re),
                "high_probability": {
                    "raw": tail_evaluation(ye, model.raw(xe), re),
                    "calibrated": tail_evaluation(ye, p, re),
                    "conservative": tail_evaluation(ye, lower, re),
                },
                "high_confidence": {
                    "qualified_predictions": int((lower >= 0.95).sum()),
                    "wins": int(ye[lower >= 0.95].sum()),
                    "win_rate": float(ye[lower >= 0.95].mean()) if (lower >= 0.95).any() else None,
                },
            }
            reports.append(report)
            legacy_model = candidates["legacy_ensemble"]
            legacy_uncertainty = uncertainty_bounds(legacy_model, samples, unc)
            legacy_diagnostics, lp, ll = prediction_diagnostics(legacy_model, xe, ye, re)
            legacy_reports.append(
                {
                    **report,
                    **legacy_diagnostics,
                    "selected_family": "legacy_ensemble",
                    "selection_note": "Established baseline retained if candidate promotion fails; inner-selection results describe the shadow candidate",
                }
            )
            for row, y, raw, prob, bound in zip(re, ye, legacy_model.raw(xe), lp, ll, strict=True):
                legacy_predictions.append(
                    {
                        "game_id": row["game_id"],
                        "team": row["team"],
                        "season": row["season"],
                        "starts_at": row["starts_at"].isoformat(),
                        "outcome": int(y),
                        "raw_probability": float(raw),
                        "calibrated_probability": float(prob),
                        "conservative_probability": float(bound),
                        "selected_family": "legacy_ensemble",
                        "test_season": test[0],
                    }
                )
            for row, y, raw, prob, bound in zip(re, ye, model.raw(xe), p, lower, strict=True):
                predictions.append(
                    {
                        "game_id": row["game_id"],
                        "team": row["team"],
                        "season": row["season"],
                        "starts_at": row["starts_at"].isoformat(),
                        "outcome": int(y),
                        "raw_probability": float(raw),
                        "calibrated_probability": float(prob),
                        "conservative_probability": float(bound),
                        "selected_family": chosen,
                        "test_season": test[0],
                    }
                )
        comparison_rows = [{**r, "starts_at": datetime.fromisoformat(r["starts_at"])} for r in predictions]
        promotion = promotion_test(
            np.array([r["outcome"] for r in predictions]),
            np.array([r["calibrated_probability"] for r in predictions]),
            np.array([r["calibrated_probability"] for r in legacy_predictions]),
            comparison_rows,
        )
        shadow_reports = reports
        if not promotion["candidate_promoted"]:
            reports, predictions, model, uncertainty = (
                legacy_reports,
                legacy_predictions,
                legacy_model,
                legacy_uncertainty,
            )
        last = reports[-1]
        used_seasons = set(last["train_seasons"] + last["calibration_seasons"] + last["uncertainty_seasons"])
        last_label = max(g.result_available_at for g in usable if g.season in used_seasons)
        version = f"{league.lower()}-{ADVANCED_VERSION}-{utcnow().strftime('%Y%m%dT%H%M%S')}-{dataset_sha[:10]}-{config_sha[:8]}"
        pooled_rows = [{**r, "starts_at": datetime.fromisoformat(r["starts_at"])} for r in predictions]
        outcomes = np.array([r["outcome"] for r in predictions])
        probabilities = np.array([r["calibrated_probability"] for r in predictions])
        summary = evaluate(outcomes, probabilities, pooled_rows)
        code_files = [
            Path(__file__),
            Path(__file__).with_name("features.py"),
            Path(__file__).with_name("evaluation.py"),
            Path(__file__).with_name("models.py"),
        ]
        meta = {
            "league": league,
            "model_version": version,
            "feature_version": ADVANCED_VERSION,
            "features": ADVANCED_FEATURES,
            "evaluation_version": TRAINING_VERSION,
            "trained_at": utcnow().isoformat(),
            "training_results_through": last_label.date().isoformat(),
            "labels_available_through": last_label.isoformat(),
            "dataset_sha256": dataset_sha,
            "configuration_sha256": config_sha,
            "configuration": config,
            "implementation_sha256": hashlib.sha256(b"".join(p.read_bytes() for p in code_files)).hexdigest(),
            "environment": {
                "python": platform.python_version(),
                **{
                    n: importlib.metadata.version(n)
                    for n in ["numpy", "scipy", "scikit-learn", "xgboost", "joblib"]
                },
            },
            "dataset_provenance": provenance or {},
            "walk_forward": reports,
            "shadow_walk_forward": shadow_reports,
            "promotion": promotion,
            "active_features": ADVANCED_FEATURES[:9]
            if last["selected_family"] == "legacy_ensemble"
            else ADVANCED_FEATURES,
            "pooled_metrics": summary,
            "probability_ranges": research_evaluation(outcomes, probabilities, pooled_rows),
            "pooled_high_probability": {
                stage: tail_evaluation(outcomes, np.array([r[field] for r in predictions]), pooled_rows)
                for stage, field in [
                    ("raw", "raw_probability"),
                    ("calibrated", "calibrated_probability"),
                    ("conservative", "conservative_probability"),
                ]
            },
            "selected_family": last["selected_family"],
            "validated": bool(
                last["brier"] < last["baseline"]["brier"]
                and last["log_loss"] < last["baseline"]["log_loss"]
                and last["expected_calibration_error"] <= 0.08
            ),
            "validation_policy": "Nested chronological family selection; separate calibration/uncertainty/test. Last holdout Brier/log loss beat calibrated home-prior baseline and ECE <=.08; high-confidence gates remain separate.",
            "uncertainty_evaluation": uncertainty,
            "known_limits": [
                "Retrospective archives; label availability imputed, not historical live receipt times",
                "No point-in-time injury, lineup, quarterback, efficiency, travel or weather feature history is available; these inputs are not fabricated",
                "Current-data completeness still gates every forecast",
                "Held-out seasons use distinct expanding models; pooled scores evaluate the procedure, not one fixed model",
                "No transaction-cost profitability is inferable without actual executable quotes, fees, liquidity and forward model versions",
            ],
        }
        inputs = directory / (version + ".games.jsonl")
        inputs.write_text(input_text)
        oos = "".join(json.dumps(r) + "\n" for r in predictions)
        (directory / (version + ".oos.jsonl")).write_text(oos)
        meta["training_input"] = {"file": inputs.name, "sha256": dataset_sha, "games": len(usable)}
        meta["oos_predictions"] = {
            "file": version + ".oos.jsonl",
            "sha256": hashlib.sha256(oos.encode()).hexdigest(),
            "rows": len(predictions),
            "provenance": "Retrospective nested chronological evaluation; no execution prices",
        }
        model.metadata = meta
        artifact = directory / (version + ".joblib")
        joblib.dump(model, artifact)
        meta["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        (directory / (version + ".json")).write_text(json.dumps(meta, indent=2))
        # Immutable version first, then atomic pointer. Legacy aliases remain supported.
        pointer = directory / (league.lower() + ".active.json")
        temp = pointer.with_suffix(".tmp")
        temp.write_text(
            json.dumps(
                {
                    "model_version": version,
                    "metadata_sha256": hashlib.sha256(
                        (directory / (version + ".json")).read_bytes()
                    ).hexdigest(),
                }
            )
        )
        temp.replace(pointer)
        return meta
