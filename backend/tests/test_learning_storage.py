"""Synthetic scheduler/data fixtures, never economic validation evidence."""

import hashlib
import json
from datetime import timedelta

import pytest
from app.config import Settings
from app.domain import utcnow
from app.kalshi import DataUnavailable
from app.learning.data import freeze, record_observation, snapshot
from app.learning.queue import JobQueue
from app.learning.registry import ModelRegistry
from app.learning.schema import DataObservation
from app.learning.storage import LearningRejected, immutable_file
from app.sports.types import Game, canonical_game_id
from sqlalchemy import func, select


@pytest.fixture
def queue(ledger):
    ModelRegistry(ledger.engine, ledger.sessions, "unused-test-directory")
    now = [utcnow()]
    q = JobQueue(ledger.engine, ledger.sessions, Settings(_env_file=None), clock=lambda: now[0])
    return q, now


def job_payload(tag="data-1"):
    return {
        "dataset_version": tag,
        "champion_version": "synthetic-champion",
        "configuration": {"families": ["logistic"]},
    }


def game(now):
    start = now - timedelta(days=1)
    return Game(
        game_id=canonical_game_id("NFL", start.date(), "DAL", "PHI"),
        league="NFL",
        season=start.year,
        game_date=start.date(),
        starts_at=start,
        home_team="PHI",
        away_team="DAL",
        home_score=24,
        away_score=10,
        status="final",
        result_available_at=start + timedelta(hours=6),
        source="SYNTHETIC-TEST-ONLY",
        observed_at=now,
    )


def test_journal_deduplicates_retrieval_only_changes_and_never_backdates(ledger):
    now = utcnow()
    g = game(now)
    with ledger.sessions.begin() as s:
        assert record_observation(s, "game", g, "synthetic", now)
    g.observed_at += timedelta(hours=1)
    with ledger.sessions.begin() as s:
        assert not record_observation(s, "game", g, "synthetic", now + timedelta(hours=1))
    assert snapshot(ledger.sessions, "NFL", now - timedelta(seconds=1))[0] == []
    selected, meta = snapshot(ledger.sessions, "NFL", now)
    assert len(selected) == 1 and meta["observations"][0]["available_at"] == now.isoformat()
    with ledger.sessions() as s:
        assert s.scalar(select(func.count()).select_from(DataObservation)) == 1


def test_score_revisions_are_immutable_and_conflicts_quarantine_training(ledger):
    now = utcnow()
    g = game(now)
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now)
    g.home_score = 0
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now + timedelta(seconds=1))
    assert len(snapshot(ledger.sessions, "NFL", now)[0]) == 1
    selected, meta = snapshot(ledger.sessions, "NFL", now + timedelta(seconds=2))
    assert not selected and meta["gaps"]["conflicting_final_scores"] == 1
    with ledger.sessions() as s:
        assert s.scalar(select(func.count()).select_from(DataObservation)) == 2


def test_invalid_identity_and_incomplete_or_future_games_cannot_enter_dataset(ledger):
    now = utcnow()
    g = game(now)
    g.game_id = "WRONG-GAME"
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now)
    selected, meta = snapshot(ledger.sessions, "NFL", now)
    assert not selected and meta["gaps"]["invalid_identity"] == 1
    g = game(now)
    g.status = "scheduled"
    g.home_score = g.away_score = None
    g.result_available_at = None
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now)
    assert not snapshot(ledger.sessions, "NFL", now)[0]
    g = game(now)
    g.result_available_at = now + timedelta(hours=1)
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now)
    assert not snapshot(ledger.sessions, "NFL", now)[0]


def test_freeze_is_repeatable_and_preserves_distinct_cutoff_provenance(ledger, tmp_path):
    now = utcnow()
    g = game(now)
    with ledger.sessions.begin() as s:
        record_observation(s, "game", g, "synthetic", now)
    games, meta = snapshot(ledger.sessions, "NFL", now)
    path, sha = freeze(tmp_path, games, meta)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    _, later = snapshot(ledger.sessions, "NFL", now + timedelta(hours=1))
    assert later["dataset_version"] == meta["dataset_version"]
    assert freeze(tmp_path, games, later) == (path, sha)
    assert len(list(tmp_path.glob("*.provenance.json"))) == 2


def test_immutable_files_reject_replacement_and_symlink_destinations(tmp_path):
    path = tmp_path / "model.json"
    immutable_file(path, b"verified")
    immutable_file(path, b"verified")
    with pytest.raises(DataUnavailable):
        immutable_file(path, b"changed")
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(DataUnavailable):
        immutable_file(link, b"verified")


def test_duplicate_requests_and_per_league_pending_limit(queue):
    q, _ = queue
    a = q.enqueue("NFL", job_payload())
    b = q.enqueue("NFL", job_payload())
    assert a["id"] == b["id"]
    with pytest.raises(LearningRejected, match="already"):
        q.enqueue("NFL", job_payload("other"))
    assert q.enqueue("NBA", job_payload())["id"] != a["id"]
    with pytest.raises(LearningRejected):
        q.enqueue("NHL", job_payload())


def test_only_one_resource_slot_and_stale_completion_is_fenced(queue):
    q, now = queue
    q.enqueue("NFL", job_payload())
    q.enqueue("NBA", job_payload())
    a = q.claim("owner1")
    assert a and q.claim("owner2") is None
    now[0] += timedelta(seconds=q.settings.learning_training_timeout_seconds + 61)
    b = q.claim("owner2")
    assert b and b["token"] != a["token"]
    with pytest.raises(LearningRejected, match="Stale"):
        q.finish(a["id"], a["token"], result={})
    assert q.finish(b["id"], b["token"], result={"fixture": True})["status"] == "completed"


def test_retry_backoff_is_durable_and_bounded(queue):
    q, now = queue
    q.enqueue("NFL", job_payload())
    for i in range(3):
        job = q.claim("worker")
        assert job
        result = q.finish(job["id"], job["token"], error_type="SyntheticFailure")
        assert result["status"] == ("queued" if i < 2 else "failed")
        assert q.claim("worker") is None
        now[0] += timedelta(hours=2)
    assert q.claim("worker") is None
    assert "SyntheticFailure" in result["error"]


def test_research_queue_never_changes_financial_state_or_clears_halt(ledger, queue):
    ledger.halt()
    before = ledger.portfolio()
    q, _ = queue
    q.enqueue("NFL", job_payload())
    a = q.claim("research")
    q.finish(a["id"], a["token"], result={})
    after = ledger.portfolio()
    assert before["cash"] == after["cash"] and after["halted"] and not ledger.history()


def test_pinned_loader_does_not_follow_changed_active_pointer(tmp_path):
    from app.ml.models import load_model

    (tmp_path / "nfl.active.json").write_text(json.dumps({"model_version": "other"}))
    with pytest.raises(DataUnavailable):
        load_model(tmp_path, "NFL", version="../unsafe", metadata_sha256="a" * 64)


def test_queue_identity_includes_code_and_champion_generation(queue):
    q, _ = queue
    payload = job_payload()
    payload.update(code_sha256="a" * 64, champion_generation=1)
    first = q.enqueue("NFL", payload)
    running = q.claim("fixture")
    q.finish(running["id"], running["token"], result={})
    changed = {**payload, "code_sha256": "b" * 64}
    second = q.enqueue("NFL", changed)
    assert second["id"] != first["id"]
    running = q.claim("fixture")
    q.finish(running["id"], running["token"], result={})
    third = q.enqueue("NFL", {**changed, "champion_generation": 3})
    assert third["id"] != second["id"]


def test_repeated_graceful_interruptions_do_not_bypass_retry_budget(queue):
    q, now = queue
    q.enqueue("NFL", job_payload())
    for index in range(q.settings.learning_max_attempts):
        current = q.claim("restarting-worker")
        result = q.finish(current["id"], current["token"], error_type="Interrupted", interrupted=True)
        assert result["status"] == ("queued" if index < q.settings.learning_max_attempts - 1 else "failed")
        now[0] += timedelta(hours=2)
    assert q.claim("restarted-again") is None
