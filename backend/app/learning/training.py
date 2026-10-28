"""Offline bounded challenger training subprocess. No provider or order client."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from ..domain import utcnow
from ..kalshi import DataUnavailable
from ..ml.evaluation import research_evaluation
from ..ml.features import ADVANCED_FEATURES, ADVANCED_VERSION, build_samples
from ..ml.models import arrays, load_model
from ..ml.validation import evaluate, fit_candidates, prediction_diagnostics, uncertainty_bounds
from ..sports.types import Game
from .patterns import pattern_report
from .registry import critical_code_sha256, runtime_check
from .storage import digest, immutable_file

FAMILIES = ("logistic", "hist_gradient", "xgboost", "ensemble")
METHOD = "fixed-budget-expanding-game-blocks-v1"


def configurations(league):
    return {
        "method": METHOD,
        "league": league,
        "families": list(FAMILIES),
        "seed": 42,
        "folds": 3,
        "block_games": 200 if league == "NFL" else 800,
        "cpu_threads": 2,
        "hyperparameters": {
            "logistic_C": 0.5,
            "xgboost_estimators": 90,
            "xgboost_depth": 3,
            "learning_rate": 0.05,
            "hist_iter": 100,
            "hist_leaf_nodes": 7,
            "hist_l2": 10,
            "calibrator_C": 1,
        },
        "policy": "Prespecified families; no selection/tuning against outer tests. Untouched paired forward evidence is mandatory for promotion.",
    }


def partitions(samples, block, folds=3):
    first = {}
    for row in samples:
        first[row["game_id"]] = row["starts_at"]
    games = sorted(first, key=lambda g: (first[g], g))
    if len(games) < block * (folds + 3):
        raise DataUnavailable("Insufficient games for bounded train/calibration/uncertainty/test partitions")
    for end in range(len(games) - block * (folds - 1), len(games) + 1, block):
        train_end, cal_end, unc_end = end - 3 * block, end - 2 * block, end - block
        groups = {
            g: 0 if i < train_end else 1 if i < cal_end else 2 if i < unc_end else 3
            for i, g in enumerate(games[:end])
        }
        limits = {p: min(first[g] for g, v in groups.items() if v == p + 1) for p in [0, 1, 2]}
        tagged = [
            {**r, "actual_season": r["season"], "season": groups[r["game_id"]]}
            for r in samples
            if r["game_id"] in groups
            and (groups[r["game_id"]] == 3 or r["label_available_at"] < limits[groups[r["game_id"]]])
        ]
        # Every learned/calibration/uncertainty label precedes the next cutoff.
        for group in [0, 1, 2, 3]:
            if not any(r["season"] == group for r in tagged):
                raise DataUnavailable("Empty leakage-safe chronological block")
        yield tagged


def safety_suite(timeout=120):
    root = Path(__file__).resolve().parents[3]
    files = [
        "backend/tests/test_finance.py",
        "backend/tests/test_paper.py",
        "backend/tests/test_drawdown_correlation.py",
        "backend/tests/test_phase4.py",
    ]
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *files], cwd=root, capture_output=True, timeout=timeout
    )
    # Do not store raw test output, environment, request URLs or credentials.
    return {
        "passed": result.returncode == 0,
        "files": files,
        "code_sha256": critical_code_sha256(),
        "scope": "Existing paper finance/execution/risk/safety tests; full project CI remains separate",
    }


def train(request, output, run_safety=True):
    league = request["league"]
    requested_code = request.get("code_sha256")
    if requested_code and requested_code != critical_code_sha256():
        raise DataUnavailable("Training implementation changed after scheduling; request a new experiment")
    config = request["configuration"]
    if league not in {"NFL", "NBA"} or config != configurations(league):
        raise DataUnavailable("Unsupported bounded experiment configuration")
    if Path(request["input_file"]).stat().st_size > 64 * 1024 * 1024:
        raise DataUnavailable("Frozen dataset exceeds the bounded 64 MiB training budget")
    raw = Path(request["input_file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != request["input_sha256"]:
        raise DataUnavailable("Frozen training input integrity failed")
    games = [Game.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    cutoff = datetime.fromisoformat(request["cutoff"])
    if cutoff.tzinfo is None or not games or len({g.game_id for g in games}) != len(games):
        raise DataUnavailable("Unique games and aware training cutoff required")
    if len(games) > 50000:
        raise DataUnavailable("Dataset exceeds the bounded 50,000-game budget")
    if any(
        g.league != league or g.status != "final" or g.result_available_at > cutoff or g.starts_at >= cutoff
        for g in games
    ):
        raise DataUnavailable("Incomplete, future or wrong-league training labels rejected")
    samples = build_samples(games, league, advanced=True)
    reports = {f: [] for f in FAMILIES}
    predictions = {f: [] for f in FAMILIES}
    final = None
    with threadpool_limits(limits=2):
        for tagged in partitions(samples, config["block_games"], config["folds"]):
            candidates = fit_candidates(tagged, [0], [1])
            xe, y, rows = arrays(tagged, [3])
            rows = [{**r, "season": r["actual_season"]} for r in rows]
            for family in FAMILIES:
                model = candidates[family]
                uncertainty_bounds(model, tagged, [2])
                diag, p, lower = prediction_diagnostics(model, xe, y, rows)
                diag.update(
                    selected_family=family,
                    first_test_date=min(r["starts_at"] for r in rows).isoformat(),
                    last_test_date=max(r["starts_at"] for r in rows).isoformat(),
                    test_seasons=sorted({r["season"] for r in rows}),
                )
                reports[family].append(diag)
                predictions[family].extend(
                    [
                        {**r, "probability": float(prob), "conservative_probability": float(bound)}
                        for r, prob, bound in zip(rows, p, lower, strict=True)
                    ]
                )
            final = (tagged, candidates, xe, y, rows)
        tagged, candidates, xe, y, rows = final
        repeated = fit_candidates(tagged, [0], [1])
        reproduced = {
            f: bool(np.array_equal(candidates[f].predict(xe), repeated[f].predict(xe))) for f in FAMILIES
        }
    safety = (
        safety_suite()
        if run_safety
        else {"passed": False, "code_sha256": critical_code_sha256(), "scope": "Not run; cannot promote"}
    )
    if requested_code and safety["code_sha256"] != requested_code:
        raise DataUnavailable("Training implementation changed during the experiment")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    input_name = request["input_sha256"] + ".games.jsonl"
    immutable_file(output / input_name, raw)
    completed = []
    for family in FAMILIES:
        version = f"{league.lower()}-learn6-{request['job_id'][:12]}-{request['attempt_token'][:8]}-{family}"
        model = candidates[family]
        allrows = predictions[family]
        yall = np.array([r["y"] for r in allrows])
        pall = np.array([r["probability"] for r in allrows])
        pooled = evaluate(yall, pall, allrows)
        last = reports[family][-1]
        baseline = candidates["home_prior"].predict(xe)
        base = evaluate(y, baseline, rows)
        last_label = max(r["label_available_at"] for r in tagged if r["season"] in [0, 1, 2])
        oos = [
            {
                k: v.isoformat()
                if hasattr(v, "isoformat")
                else v.tolist()
                if isinstance(v, np.ndarray)
                else v
                for k, v in r.items()
                if k not in ["x", "actual_season"]
            }
            for r in allrows
        ]
        oos_bytes = ("".join(json.dumps(r, sort_keys=True) + "\n" for r in oos)).encode()
        meta = {
            "league": league,
            "model_version": version,
            "feature_version": ADVANCED_VERSION,
            "features": ADVANCED_FEATURES,
            "active_features": ADVANCED_FEATURES,
            "selected_family": family,
            "learning_job_id": request["job_id"],
            "chronology_checks_passed": True,
            "trained_at": utcnow().isoformat(),
            "training_results_through": last_label.date().isoformat(),
            "labels_available_through": last_label.isoformat(),
            "dataset_sha256": request["input_sha256"],
            "dataset_version": request["dataset_version"],
            "configuration": config,
            "configuration_sha256": digest(config),
            "evaluation_version": METHOD,
            "walk_forward": reports[family],
            "pooled_metrics": pooled,
            "probability_ranges": research_evaluation(yall, pall, allrows),
            "training_input": {"file": input_name, "sha256": request["input_sha256"]},
            "oos_predictions": {
                "file": version + ".oos.jsonl",
                "sha256": hashlib.sha256(oos_bytes).hexdigest(),
            },
            "reproducibility": {
                "passed": reproduced[family],
                "method": "Repeat fit from identical frozen input/config, compare all final holdout probabilities exactly",
            },
            "safety_checks": safety,
            "champion_version_at_training": request["champion_version"],
            "validated": bool(
                last["brier"] < base["brier"]
                and last["log_loss"] < base["log_loss"]
                and last["expected_calibration_error"] <= 0.08
            ),
            "environment": {
                "python": platform.python_version(),
                **{
                    n: importlib.metadata.version(n)
                    for n in ["numpy", "scipy", "scikit-learn", "xgboost", "joblib"]
                },
            },
            "known_limits": [
                "Retrospective expanding-model diagnostics, not untouched forward evidence for this final artifact",
                "Results/availability release times are conservatively imputed within historical feature replay",
                "No point-in-time injury/lineup/weather/advanced-stat effects fabricated",
                "No executable profitability claim or automatic champion activation",
            ],
            "patterns": pattern_report(allrows, pall),
        }
        runtime_check(model, meta)
        model.metadata = meta
        artifact = output / (version + ".joblib")
        joblib.dump(model, artifact)
        artifact.chmod(0o600)
        meta["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        immutable_file(output / (version + ".oos.jsonl"), oos_bytes)
        metadata_bytes = (json.dumps(meta, indent=2) + "\n").encode()
        immutable_file(output / (version + ".json"), metadata_bytes)
        expected = hashlib.sha256(metadata_bytes).hexdigest()
        load_model(output, league, version=version, metadata_sha256=expected)
        completed.append(
            {
                "version": version,
                "metadata_sha256": expected,
                "validated": meta["validated"],
                "family": family,
                "metrics": {
                    k: pooled[k]
                    for k in ["games", "accuracy", "brier", "log_loss", "expected_calibration_error"]
                },
            }
        )
    return {
        "candidates": completed,
        "league": league,
        "job_id": request["job_id"],
        "dataset_version": request["dataset_version"],
        "automatic_promotion": False,
        "safety_checks": safety,
        "new_models": len(completed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024 * 1024, 256 * 1024 * 1024))
    request = json.loads(args.request.read_text())
    if os.name == "posix":
        cpu_limit = max(10, min(1800, int(request.get("timeout_seconds", 300))))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))
    result = train(request, args.output)
    immutable_file(args.output.parent / "result.json", (json.dumps(result, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
