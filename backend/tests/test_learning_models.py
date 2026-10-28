"""Synthetic promotion, rollback and research tests, never real improvement evidence."""

import copy
import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import joblib
import pytest
from app.config import Settings
from app.domain import PaperOrderRequest, utcnow
from app.execution import PaperExecution
from app.kalshi import DataUnavailable
from app.learning.patterns import pattern_report
from app.learning.registry import ModelRegistry, critical_code_sha256
from app.learning.schema import Champion, LearningEvent, ModelEntry
from app.learning.shadow import forward_review
from app.learning.storage import LearningRejected
from app.learning.training import configurations, partitions, train
from app.ml.features import build_samples
from app.ml.models import load_model
from app.paper import RiskRejected
from sqlalchemy import select
from test_phase4 import book as _book
from test_phase4 import prediction as _prediction
from test_phase5_models import fitted as _fitted


@pytest.fixture(scope="module")
def phase5_fitted(tmp_path_factory):
    return _fitted.__wrapped__(tmp_path_factory)


@pytest.fixture
def book(market):
    return _book.__wrapped__(market)


@pytest.fixture
def prediction():
    return _prediction.__wrapped__()


CHECKS = [
    "dataset_integrity",
    "no_leakage",
    "reproducible",
    "calibration",
    "credible_forward_improvement",
    "runtime_compatible",
    "paper_safety",
    "no_critical_regression",
]


def write_test_model(source, folder, version, job_id=None):
    model, meta = load_model(source, "NFL")
    model = copy.deepcopy(model)
    meta = copy.deepcopy(meta)
    meta.update(
        model_version=version,
        validated=True,
        learning_job_id=job_id,
        chronology_checks_passed=True,
        reproducibility={"passed": True, "scope": "SYNTHETIC CONTROL FIXTURE ONLY"},
        safety_checks={
            "passed": True,
            "code_sha256": critical_code_sha256(),
            "scope": "SYNTHETIC CONTROL FIXTURE ONLY",
        },
    )
    model.metadata = meta
    folder.mkdir(parents=True, exist_ok=True)
    artifact = folder / (version + ".joblib")
    joblib.dump(model, artifact)
    meta["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    raw = (json.dumps(meta, indent=2) + "\n").encode()
    (folder / (version + ".json")).write_bytes(raw)
    for ref in [meta["training_input"], meta["oos_predictions"]]:
        if (source / ref["file"]).resolve() != (folder / ref["file"]).resolve():
            shutil.copyfile(source / ref["file"], folder / ref["file"])
    return meta, hashlib.sha256(raw).hexdigest()


@pytest.fixture
def registry(ledger, tmp_path, phase5_fitted):
    source, _, _ = phase5_fitted
    folder = tmp_path / "models"
    base, _ = write_test_model(source, folder, "nfl-synthetic-champion")
    reg = ModelRegistry(ledger.engine, ledger.sessions, folder)
    reg.bootstrap({"NFL": base})
    for version in ["nfl-synthetic-candidate", "nfl-synthetic-other"]:
        meta, sha = write_test_model(source, folder, version)
        with reg.tx() as s:
            s.add(
                ModelEntry(
                    version=version,
                    league="NFL",
                    created_at=utcnow(),
                    status="shadow",
                    metadata_sha256=sha,
                    metadata_json=json.dumps(meta),
                    evidence=json.dumps(
                        {
                            "champion_version": base["model_version"],
                            "champion_generation": 1,
                            "recommended": False,
                        }
                    ),
                )
            )
    return reg


def qualify(reg, version="nfl-synthetic-candidate", **changes):
    with reg.tx() as s:
        row = s.get(ModelEntry, version)
        row.status = "recommended"
        evidence = {
            "champion_version": "nfl-synthetic-champion",
            "champion_generation": 1,
            "recommended": True,
            "checks": {k: True for k in CHECKS},
            "scope": "SYNTHETIC QUALIFIED-GATE FIXTURE, NOT ACTUAL RESEARCH",
        }
        evidence.update(changes)
        row.evidence = json.dumps(evidence)


def test_no_automatic_promotion_and_current_version_is_pinned(registry):
    reg = registry
    before = reg.current("NFL")
    (reg.directory / "nfl.active.json").write_text(
        json.dumps({"model_version": "nfl-synthetic-other", "metadata_sha256": "0" * 64})
    )
    model, meta = reg.load(before["version"])
    assert meta["model_version"] == "nfl-synthetic-champion" and reg.current("NFL") == before
    with pytest.raises(LearningRejected, match="forward"):
        reg.decide(
            "nfl-synthetic-candidate", "approve", before["version"], 1, "synthetic-test", "Fixture request"
        )


@pytest.mark.parametrize("check", CHECKS)
def test_any_failed_verification_prevents_approval(registry, check):
    reg = registry
    qualify(reg)
    with reg.tx() as s:
        row = s.get(ModelEntry, "nfl-synthetic-candidate")
        e = json.loads(row.evidence)
        e["checks"][check] = False
        row.evidence = json.dumps(e)
    with pytest.raises(LearningRejected, match="incomplete"):
        reg.decide(
            "nfl-synthetic-candidate", "approve", "nfl-synthetic-champion", 1, "test", "Fixture request"
        )
    assert reg.current("NFL")["generation"] == 1


def test_controlled_approved_promotion_and_rollback_are_auditable_and_preserve_halt(registry, ledger):
    reg = registry
    qualify(reg)
    ledger.halt()
    before = ledger.portfolio()["cash"]
    promoted = reg.decide(
        "nfl-synthetic-candidate",
        "approve",
        "nfl-synthetic-champion",
        1,
        "test",
        "Synthetic controlled approval",
    )
    assert promoted["generation"] == 2 and not promoted["automatic"]
    reverted = reg.decide(
        "nfl-synthetic-champion",
        "rollback",
        "nfl-synthetic-candidate",
        2,
        "test",
        "Synthetic controlled rollback",
    )
    assert (
        reverted["generation"] == 3 and ledger.portfolio()["halted"] and ledger.portfolio()["cash"] == before
    )
    with reg.sessions() as s:
        actions = [r.action for r in s.scalars(select(LearningEvent))]
    assert "promotion_approved" in actions and "rollback_approved" in actions


def test_concurrent_promotions_have_exactly_one_winner(registry):
    reg = registry
    qualify(reg)
    qualify(reg, "nfl-synthetic-other")

    def attempt(version):
        try:
            return reg.decide(
                version, "approve", "nfl-synthetic-champion", 1, "test", "Concurrent synthetic approval"
            )["version"]
        except LearningRejected:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["nfl-synthetic-candidate", "nfl-synthetic-other"]))
    assert sum(r is not None for r in results) == 1 and reg.current("NFL")["generation"] == 2


@pytest.mark.parametrize("fault", ["missing", "corrupt", "input", "stale_code", "stale_generation"])
def test_corrupt_or_stale_approval_retains_champion(registry, fault):
    reg = registry
    qualify(reg)
    version = "nfl-synthetic-candidate"
    if fault == "missing":
        (reg.directory / (version + ".joblib")).unlink()
    if fault == "corrupt":
        (reg.directory / (version + ".joblib")).write_bytes(b"corrupt")
    if fault == "input":
        with reg.sessions() as s:
            meta = json.loads(s.get(ModelEntry, version).metadata_json)
        (reg.directory / meta["training_input"]["file"]).write_bytes(b"changed data")
    if fault == "stale_code":
        path = reg.directory / (version + ".json")
        meta = json.loads(path.read_text())
        meta["safety_checks"]["code_sha256"] = "0" * 64
        path.write_text(json.dumps(meta))
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        with reg.tx() as s:
            s.get(ModelEntry, version).metadata_sha256 = sha
    if fault == "stale_generation":
        qualify(reg, champion_generation=2)
    with pytest.raises((DataUnavailable, LearningRejected)):
        reg.decide(version, "approve", "nfl-synthetic-champion", 1, "test", "Fault fixture")
    assert reg.current("NFL")["version"] == "nfl-synthetic-champion"


def test_failed_rollback_and_never_active_target_retain_current(registry):
    reg = registry
    qualify(reg)
    reg.decide("nfl-synthetic-candidate", "approve", "nfl-synthetic-champion", 1, "test", "Fixture approval")
    with pytest.raises(LearningRejected, match="never"):
        reg.decide(
            "nfl-synthetic-other", "rollback", "nfl-synthetic-candidate", 2, "test", "Never active fixture"
        )
    (reg.directory / "nfl-synthetic-champion.joblib").unlink()
    with pytest.raises(DataUnavailable):
        reg.decide(
            "nfl-synthetic-champion", "rollback", "nfl-synthetic-candidate", 2, "test", "Missing prior model"
        )
    assert reg.current("NFL")["version"] == "nfl-synthetic-candidate"


def test_weak_rejection_never_changes_champion(registry):
    reg = registry
    assert (
        reg.decide(
            "nfl-synthetic-candidate", "reject", "nfl-synthetic-champion", 1, "test", "Synthetic weak model"
        )["status"]
        == "rejected"
    )
    assert reg.current("NFL")["generation"] == 1


async def test_champion_replacement_during_quote_wait_cannot_fill(ledger, book, prediction):
    f = prediction.model_copy(update={"model_version": "synthetic-before"})
    with ledger.sessions.begin() as s:
        s.add(Champion(league="NFL", version=f.model_version, generation=1, changed_at=utcnow()))

    class Client:
        async def executable_market(self, ticker):
            with ledger.sessions.begin() as s:
                c = s.get(Champion, "NFL")
                c.version = "synthetic-after"
                c.generation = 2
            return book

    forecaster = SimpleNamespace(generations={"NFL": 1}, forecast=lambda m: f)
    execution = PaperExecution(
        Client(), ledger, Settings(_env_file=None, paper_execution_latency_ms=0), forecaster
    )
    with pytest.raises(RiskRejected, match="Champion changed"):
        await execution.submit(
            PaperOrderRequest(
                request_id="synthetic-model-fence",
                ticker=book.ticker,
                side="yes",
                quantity=1,
                limit_price=book.yes_ask,
            ),
            book,
            f,
        )
    assert not ledger.history() and ledger.portfolio()["cash"] == 1000


def pairs(n=100):
    now = utcnow()
    return [
        {
            "game_id": str(i),
            "team": "PHI",
            "season": 2025,
            "starts_at": now - timedelta(weeks=20 - i // 10),
            "cutoff": now - timedelta(weeks=20 - i // 10, hours=1),
            "y": 1,
            "candidate": 0.96,
            "champion": 0.55,
        }
        for i in range(n)
    ]


def test_forward_gate_requires_games_weeks_and_credible_calibration():
    assert not forward_review(pairs(99), 100, 10, 1)["ready"]
    few_weeks = [{**r, "starts_at": utcnow()} for r in pairs()]
    assert not forward_review(few_weeks, 100, 10, 1)["ready"]
    report = forward_review(pairs(120), 100, 10, 1)
    assert report["ready"] and report["frozen"] and report["games"] == 100 and report["improvement"]
    assert report["paired_brier_interval"][1] < 0
    bad = [{**r, "candidate": 0.99, "y": i % 2} for i, r in enumerate(pairs())]
    assert not forward_review(bad, 100, 10, 1)["improvement"]
    assert forward_review(pairs(), 100, 10, 3)["alpha_budget"] < report["alpha_budget"]


def test_partitions_filter_delayed_labels_and_never_split_a_game(phase5_fitted):
    _, _, games = phase5_fitted
    samples = build_samples(games, "NFL", advanced=True)
    for block in partitions(samples, 200):
        for group in [0, 1, 2]:
            left = [r for r in block if r["season"] == group]
            right = [r for r in block if r["season"] == group + 1]
            assert max(r["label_available_at"] for r in left) < min(r["starts_at"] for r in right)
        grouped = {}
        for row in block:
            grouped.setdefault(row["game_id"], set()).add(row["season"])
        assert all(len(v) == 1 for v in grouped.values())


def test_bounded_trainer_writes_only_challengers_and_reproduces(phase5_fitted, tmp_path):
    folder, meta, _ = phase5_fitted
    input_path = folder / meta["training_input"]["file"]
    request = {
        "league": "NFL",
        "configuration": configurations("NFL"),
        "input_file": str(input_path),
        "input_sha256": meta["training_input"]["sha256"],
        "cutoff": utcnow().isoformat(),
        "job_id": "a" * 64,
        "attempt_token": "b" * 32,
        "dataset_version": "c" * 64,
        "champion_version": meta["model_version"],
    }
    active = (folder / "nfl.active.json").read_bytes()
    result = train(request, tmp_path / "models", run_safety=False)
    assert result["new_models"] == 4 and not result["automatic_promotion"]
    assert (folder / "nfl.active.json").read_bytes() == active and not list(
        (tmp_path / "models").glob("*.active.json")
    )
    for item in result["candidates"]:
        _, m = load_model(
            tmp_path / "models", "NFL", version=item["version"], metadata_sha256=item["metadata_sha256"]
        )
        assert (
            m["reproducibility"]["passed"]
            and m["chronology_checks_passed"]
            and not m["safety_checks"]["passed"]
        )
        assert m["pooled_metrics"]["games"] == 600
    request["input_sha256"] = "0" * 64
    with pytest.raises(DataUnavailable, match="integrity"):
        train(request, tmp_path / "bad", run_safety=False)


def test_pattern_reports_are_exploratory_adjusted_and_missing_is_unavailable(phase5_fitted):
    _, _, games = phase5_fitted
    rows = build_samples(games, "NFL", advanced=True)
    report = pattern_report(rows)
    assert len(report["findings"]) == 4 and all(
        r["improves_champion"] is None and r["exploratory"] for r in report["findings"]
    )
    assert all(r.get("holm_adjusted_p", 1) >= r["p"] for r in report["findings"] if r["p"] is not None)
    assert all(r["effect"] is None and r["interval_95"] is None for r in pattern_report([])["findings"])
