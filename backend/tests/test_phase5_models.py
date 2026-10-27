"""Synthetic model/security fixtures; never trading performance evidence."""

import hashlib
import io
import json
import tarfile
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest
from app.kalshi import DataUnavailable
from app.ml.artifacts import export_bundle, restore_bundle
from app.ml.evaluation import research_evaluation
from app.ml.features import ADVANCED_FEATURES, build_samples
from app.ml.models import load_model
from app.ml.validation import FAMILIES, ResearchModel, promotion_test, select_family, train_validated
from app.sports.providers import SportsDataIO, TheOddsAPI
from app.sports.types import Game


def fixture_game(year, index, home_score=24, away_score=10):
    start = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=index)
    return Game(
        game_id=f"NFL-SYNTHETIC-{year}-{index}",
        league="NFL",
        season=year,
        game_date=start.date(),
        starts_at=start,
        home_team="PHI" if index % 2 == 0 else "DAL",
        away_team="DAL" if index % 2 == 0 else "PHI",
        home_score=home_score,
        away_score=away_score,
        status="final",
        result_available_at=start + timedelta(hours=6),
        source="SYNTHETIC-TEST-ONLY",
    )


@pytest.fixture(scope="module")
def fitted(tmp_path_factory):
    folder = tmp_path_factory.mktemp("phase5-synthetic-model")
    rng = np.random.default_rng(42)
    games = [
        fixture_game(year, i, 28 if (i % 2 == 0) == (rng.random() < 0.8) else 10, 14)
        for year in range(2016, 2024)
        for i in range(200)
    ]
    meta = train_validated(games, "NFL", folder, folds=1, as_of=datetime(2025, 1, 1, tzinfo=UTC))
    return folder, meta, games


def test_nested_selection_precedes_uncertainty_and_test(fitted):
    folder, meta, games = fitted
    report = meta["walk_forward"][0]
    inner = report["inner_selection"]
    assert max(inner["train_seasons"]) < min(inner["calibration_seasons"]) < min(inner["validation_seasons"])
    assert (
        max(inner["validation_seasons"])
        < min(report["calibration_seasons"])
        < min(report["uncertainty_seasons"])
        < min(report["test_seasons"])
    )
    assert inner["selected_before_test_labels"] and report["selected_family"] in FAMILIES
    assert meta["features"] == ADVANCED_FEATURES and meta["dataset_sha256"] and meta["implementation_sha256"]
    assert meta["labels_available_through"] < report["first_test_date"]
    assert (
        hashlib.sha256((folder / meta["training_input"]["file"]).read_bytes()).hexdigest()
        == meta["training_input"]["sha256"]
    )
    model, loaded = load_model(folder, "NFL")
    assert loaded["model_version"] == meta["model_version"]
    assert np.isfinite(model.predict(np.zeros((2, len(ADVANCED_FEATURES))))).all()


def test_one_standard_error_selection_prefers_simpler_close_candidate():
    reports = {f: {"brier": 0.21, "log_loss": 0.6, "selection_standard_error": 0.02} for f in FAMILIES}
    reports["ensemble"]["brier"] = 0.20
    assert select_family(reports) == "home_prior"
    reports["ensemble"]["selection_standard_error"] = 0.001
    assert select_family(reports) == "ensemble"


def test_future_and_current_labels_cannot_change_pregame_advanced_features():
    games = [fixture_game(2023, i) for i in range(4)]
    before = build_samples(games, "NFL", advanced=True)
    changed = [
        g.model_copy(update={"home_score": 0, "away_score": 99}) if i == 2 else g for i, g in enumerate(games)
    ]
    after = build_samples(changed, "NFL", advanced=True)
    assert np.array_equal(before[4]["x"], after[4]["x"])
    assert not np.array_equal(before[6]["x"], after[6]["x"])
    assert len(before[0]["x"]) == len(ADVANCED_FEATURES)


def test_delayed_result_cannot_enter_advanced_state_early():
    a = fixture_game(2023, 0)
    a.result_available_at = a.starts_at + timedelta(days=3)
    b = fixture_game(2023, 1)
    samples = build_samples([a, b], "NFL", advanced=True)
    assert samples[2]["x"][7] == 0


def test_sparse_high_confidence_bounds_are_zero():
    model = ResearchModel()
    model.bounds = [{"low": 0.9, "high": 1.00001, "effective_games": 80, "lower": 0, "upper": 1}]
    assert model.interval(0.97) == (0, 1, 80)


def test_probability_ranges_include_uncertainty_and_empty_metrics():
    rows = [
        {
            "game_id": str(i),
            "team": "PHI",
            "season": 2024,
            "starts_at": datetime(2024, 1, 1, tzinfo=UTC) + timedelta(days=i * 7),
        }
        for i in range(20)
    ]
    r = research_evaluation([1] * 19 + [0], [0.92] * 20, rows)
    assert [b["low"] for b in r["bins"]] == [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95]
    tail = r["bins"][-2]
    assert tail["games"] == 20 and tail["mean_probability"] == pytest.approx(0.92)
    assert tail["log_loss"] is not None and tail["exact_binomial_95"]["lower"] < 0.95
    assert r["bins"][-1]["brier"] is None and r["bins"][-1]["log_loss"] is None
    mirrored = rows + [{**q, "team": "DAL"} for q in rows]
    assert research_evaluation([1] * 20 + [0] * 20, [0.92] * 20 + [0.08] * 20, mirrored)["unique_games"] == 20


def test_bundle_roundtrip_clean_directory_retains_predictions(fitted, tmp_path):
    folder, meta, _ = fitted
    bundle = tmp_path / "models.tar.gz"
    info = export_bundle(folder, bundle, ["NFL"])
    target = tmp_path / "clean-cloud" / "models"
    restored = restore_bundle(bundle, target, info["sha256"])
    a, _ = load_model(folder, "NFL")
    b, _ = load_model(target, "NFL")
    assert restored["restored"]["NFL"] == meta["model_version"]
    x = np.zeros((3, len(ADVANCED_FEATURES)))
    assert np.array_equal(a.predict(x), b.predict(x))
    assert (target / meta["training_input"]["file"]).exists()


@pytest.mark.parametrize("fault", ["checksum", "metadata", "version", "league", "features"])
def test_corrupt_or_mismatched_models_fail_closed(fitted, tmp_path, fault):
    import shutil

    folder, meta, _ = fitted
    target = tmp_path / "models"
    shutil.copytree(folder, target)
    pointer = target / "nfl.active.json"
    active = json.loads(pointer.read_text())
    path = target / (meta["model_version"] + ".json")
    if fault == "checksum":
        with (target / (meta["model_version"] + ".joblib")).open("ab") as f:
            f.write(b"CORRUPT")
    elif fault == "metadata":
        path.write_text("{}")
    else:
        d = json.loads(path.read_text())
        if fault == "version":
            d["model_version"] = "wrong-serialized-version"
        if fault == "league":
            d["league"] = "NBA"
        if fault == "features":
            d["features"] = ["unsupported"]
        path.write_text(json.dumps(d))
        active["metadata_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        pointer.write_text(json.dumps(active))
    with pytest.raises(DataUnavailable, match="integrity|version"):
        load_model(target, "NFL")


def test_missing_model_and_untrusted_bundle_rejected(tmp_path):
    with pytest.raises(DataUnavailable):
        load_model(tmp_path, "NBA")
    file = tmp_path / "arbitrary.tar.gz"
    file.write_bytes(b"not a trusted bundle")
    with pytest.raises(DataUnavailable, match="SHA256"):
        restore_bundle(file, tmp_path / "out", "0" * 64)


@pytest.mark.parametrize(
    "name,kind", [("../escape", tarfile.REGTYPE), ("/absolute", tarfile.REGTYPE), ("link", tarfile.SYMTYPE)]
)
def test_bundle_path_traversal_and_links_rejected(tmp_path, name, kind):
    bundle = tmp_path / "unsafe.tar.gz"
    with tarfile.open(bundle, "w:gz") as t:
        info = tarfile.TarInfo(name)
        info.type = kind
        info.size = 1 if kind == tarfile.REGTYPE else 0
        t.addfile(info, io.BytesIO(b"x") if info.size else None)
    with pytest.raises(DataUnavailable):
        restore_bundle(bundle, tmp_path / "out", hashlib.sha256(bundle.read_bytes()).hexdigest())
    assert not (tmp_path / "escape").exists()


@pytest.mark.parametrize(
    "status,code,reason",
    [
        (401, "INVALID_KEY", "credential_invalid"),
        (401, "OUT_OF_USAGE_CREDITS", "quota_exhausted"),
        (403, "NO_ACCESS", "subscription_access_denied"),
        (429, None, "rate_limited"),
    ],
)
async def test_provider_errors_classify_without_exposing_keys(status, code, reason):
    p = TheOddsAPI(
        "SYNTHETIC-SECRET",
        httpx.MockTransport(
            lambda r: httpx.Response(
                status, json={"error_code": code, "message": "SYNTHETIC-SECRET must never leak"}
            )
        ),
    )
    try:
        with pytest.raises(DataUnavailable, match=reason) as exc:
            await p.fetch("NBA")
        assert "SYNTHETIC-SECRET" not in str(exc.value)
    finally:
        await p.close()


async def test_missing_production_entitlement_never_requests_injuries():
    calls = []
    p = SportsDataIO("SYNTHETIC-SECRET", False, httpx.MockTransport(lambda r: calls.append(r)))
    try:
        with pytest.raises(DataUnavailable, match="entitlement"):
            await p.fetch("NFL", 2026)
        assert not calls
    finally:
        await p.close()


@pytest.mark.parametrize("candidate", [0.6, 0.5, 0.1])
def test_promotion_rejects_identical_or_worse_candidate(candidate):
    rows = [
        {"game_id": str(i), "starts_at": datetime(2024, 1, 1, tzinfo=UTC) + timedelta(weeks=i)}
        for i in range(30)
    ]
    report = promotion_test(np.ones(30), np.full(30, candidate), np.full(30, 0.6), rows)
    assert not report["candidate_promoted"]


def test_promotion_requires_both_cluster_evidence_and_lower_log_loss():
    rows = [
        {"game_id": str(i), "starts_at": datetime(2024, 1, 1, tzinfo=UTC) + timedelta(weeks=i)}
        for i in range(30)
    ]
    assert promotion_test(np.ones(30), np.full(30, 0.8), np.full(30, 0.6), rows)["candidate_promoted"]
    assert not promotion_test(np.ones(5), np.full(5, 0.8), np.full(5, 0.6), rows[:5])["candidate_promoted"]
