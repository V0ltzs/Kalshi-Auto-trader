"""Read-only parity probes for trusted artifacts; never trains or promotes models."""

import hashlib
import json
import platform
import re
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .models import load_model

LIBRARIES = ("numpy", "scipy", "scikit-learn", "xgboost", "joblib")


def versions():
    return {name: version(name) for name in LIBRARIES}


def probe(directory: Path, league: str, model_version: str):
    metadata = directory / (model_version + ".json")
    # load_model validates version syntax and both immutable hashes before deserializing.
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", model_version):
        raise ValueError("Invalid model version")
    digest = hashlib.sha256(metadata.read_bytes()).hexdigest()
    model, meta = load_model(directory, league, version=model_version, metadata_sha256=digest)
    count = len(meta["features"])
    vectors = np.array([np.zeros(count), np.linspace(-0.5, 0.5, count), np.linspace(0.5, -0.5, count)])
    predictions = model.predict(vectors)
    if not np.isfinite(predictions).all():
        raise ValueError("Nonfinite portability predictions")
    return {
        "league": league,
        "version": model_version,
        "metadata_sha256": digest,
        "artifact_sha256": meta["artifact_sha256"],
        "predictions": predictions.tolist(),
        "intervals": [list(model.interval(float(p))) for p in predictions],
    }


def reference(directory: Path, selections: list[tuple[str, str]]):
    if not selections or len(set(selections)) != len(selections):
        raise ValueError("Explicit unique model selections required")
    return {
        "schema": 1,
        "source_machine": platform.machine(),
        "libraries": versions(),
        "models": [probe(directory, league, name) for league, name in selections],
        "purpose": "Synthetic numerical portability probes only; no profitability or model-quality evidence",
    }


def verify(directory: Path, path: Path, expected_sha256: str):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Reference checksum mismatch")
    baseline = json.loads(raw)
    if baseline["schema"] != 1 or baseline["libraries"] != versions() or not baseline["models"]:
        raise ValueError("Reference schema/library versions/models mismatch")
    for row in baseline["models"]:
        actual = probe(directory, row["league"], row["version"])
        for key in ("artifact_sha256", "metadata_sha256"):
            if actual[key] != row[key]:
                raise ValueError("Artifact/metadata changed")
        for key in ("predictions", "intervals"):
            if not np.allclose(actual[key], row[key], rtol=0, atol=1e-8):
                raise ValueError("Numerical portability mismatch; deployment must remain stopped")
    return {"models_checked": len(baseline["models"]), "machine": platform.machine(), "status": "passed"}
