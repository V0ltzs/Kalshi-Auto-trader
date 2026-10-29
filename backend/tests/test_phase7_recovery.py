"""Restorable private snapshots on new SQLite and real PostgreSQL databases only."""

import json
from decimal import Decimal as D
from pathlib import Path

import pytest
from app.database import Account, Audit, make_database
from app.domain import PaperOrderRequest, utcnow
from app.learning.schema import LearningJob, LearningState
from app.operations import BotController
from app.paper import PaperEngine
from app.recovery import RecoveryError, backup, copy_sqlite, fingerprints, restore, sha256
from sqlalchemy import select
from test_phase4 import book as _book
from test_phase4 import prediction as _prediction
from test_phase4 import settings


@pytest.fixture
def book(market):
    return _book.__wrapped__(market)


@pytest.fixture
def prediction():
    return _prediction.__wrapped__()


def test_backup_restores_trade_cash_risk_and_halt_without_overwrite(
    recovery_pair, tmp_path, book, prediction
):
    source_url, target_url = recovery_pair
    engine, sessions = make_database(source_url)
    try:
        paper = PaperEngine(engine, sessions, D(1000))
        order = PaperOrderRequest(
            request_id="SYNTHETIC-RECOVERY-ONLY",
            ticker=book.ticker,
            side="yes",
            quantity=1,
            limit_price=D(".50"),
            acknowledge_provisional=False,
        )
        paper.fill(order, book, prediction)
        paper.settle(order.request_id, "yes")
        paper.settle(order.request_id, "yes")  # No duplicate payout.
        paper.halt()
        with sessions.begin() as s:
            s.add(LearningState(id=1, enabled=False))
        research = tmp_path / "research"
        research.mkdir(mode=0o700)
        (research / "models").mkdir(mode=0o700)
        (research / "SYNTHETIC-EVIDENCE.json").write_text(json.dumps({"scope": "SYNTHETIC BACKUP TEST ONLY"}))
        before = fingerprints(engine)
        result = backup(engine, research, tmp_path / "backups")
        directory = Path(result["directory"])
        assert (
            directory / "database.dump"
            if engine.dialect.name == "postgresql"
            else directory / "database.sqlite"
        ).stat().st_mode & 0o777 == 0o600
        report = restore(directory, result["manifest_sha256"], target_url, tmp_path / "restored-research")
        assert report["financial_rows_unchanged"] and report["paper_authority_off"]
        restored, restored_sessions = make_database(target_url)
        try:
            after = fingerprints(restored)
            for table in ["paper_account", "paper_trades", "risk_policy", "audit_log", "learning_state"]:
                assert before[table] == after[table]
            with restored_sessions() as s:
                assert s.get(Account, 1).halted
            with pytest.raises(RecoveryError, match="NEW artifact|nonempty|NEW database"):
                restore(directory, result["manifest_sha256"], target_url, tmp_path / "another-new-research")
            (directory / "research/SYNTHETIC-EVIDENCE.json").write_text("corrupt")
            with pytest.raises(RecoveryError, match="Research backup integrity"):
                restore(directory, result["manifest_sha256"], target_url, tmp_path / "no-overwrite")
        finally:
            restored.dispose()
    finally:
        engine.dispose()


def test_backup_refuses_active_workers_and_unsafe_artifact_paths(durable_db, tmp_path):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, D(1000))
    paper.halt()
    controller = BotController(paper, settings())
    controller.claim()
    with sessions.begin() as s:
        s.add(LearningState(id=1, enabled=False))
    research = tmp_path / "research"
    research.mkdir()
    try:
        with pytest.raises(RecoveryError, match="Stop backend"):
            backup(engine, research, tmp_path / "backups")
    finally:
        controller.release()
    (research / "link").symlink_to(tmp_path / "outside")
    with pytest.raises(RecoveryError, match="symlink|dedicated"):
        backup(engine, research, tmp_path / "backups")


@pytest.mark.parametrize("recovery_pair", ["postgresql"], indirect=True)
def test_stopped_sqlite_copy_to_postgres_preserves_source_and_sequences(recovery_pair, tmp_path):
    _, target_url = recovery_pair
    source = tmp_path / "copy-source.db"
    engine, sessions = make_database("sqlite:///" + str(source))
    paper = PaperEngine(engine, sessions, D(1000))
    paper.halt()
    with sessions.begin() as s:
        s.add(LearningState(id=1, enabled=False))
        s.add(Audit(timestamp=utcnow(), action="SYNTHETIC_COPY", detail="Synthetic fixture only"))
    original = fingerprints(engine)
    research = tmp_path / "copy-source-research"
    research.mkdir()
    (research / "models").mkdir()
    (research / "synthetic.txt").write_text("SYNTHETIC TEST ONLY")
    try:
        result = copy_sqlite(source, research, target_url, tmp_path / "copy-target-research")
        assert result["source_unchanged"] and fingerprints(engine) == original
        target, target_sessions = make_database(target_url)
        try:
            with target_sessions.begin() as s:
                assert s.get(Account, 1).halted
                s.add(Audit(timestamp=utcnow(), action="AFTER_COPY", detail="Sequence must advance"))
            with target_sessions() as s:
                rows = list(s.scalars(select(Audit)))
                assert len(rows) == original["audit_log"]["rows"] + 1
                assert sum(r.action == "AFTER_COPY" for r in rows) == 1
        finally:
            target.dispose()
    finally:
        engine.dispose()


def test_queued_training_inputs_relocate_after_verified_restore(recovery_pair, tmp_path):
    source_url, target_url = recovery_pair
    engine, sessions = make_database(source_url)
    research = tmp_path / "pending-research"
    research.mkdir()
    input_file = research / "SYNTHETIC-input.jsonl"
    input_file.write_text('{"scope":"SYNTHETIC PENDING INPUT ONLY"}\n')
    try:
        PaperEngine(engine, sessions, D(1000)).halt()
        with sessions.begin() as s:
            s.add(LearningState(id=1, enabled=False))
            s.add(
                LearningJob(
                    id="a" * 64,
                    league="NFL",
                    created_at=utcnow(),
                    status="queued",
                    not_before=utcnow(),
                    attempts=0,
                    payload=json.dumps(
                        {
                            "input_file": str(input_file),
                            "input_sha256": sha256(input_file),
                            "scope": "SYNTHETIC ONLY",
                        }
                    ),
                )
            )
        result = backup(engine, research, tmp_path / "pending-backups")
        target_root = tmp_path / "new-pending-research"
        report = restore(Path(result["directory"]), result["manifest_sha256"], target_url, target_root)
        assert report["queued_inputs_relocated"] == 1
        target, target_sessions = make_database(target_url)
        try:
            with target_sessions() as s:
                job = s.get(LearningJob, "a" * 64)
                assert job.status == "queued"
                path = Path(json.loads(job.payload)["input_file"])
                assert path == target_root / input_file.name and sha256(path) == sha256(input_file)
                assert s.get(Account, 1).halted
            with sessions() as s:
                assert json.loads(s.get(LearningJob, "a" * 64).payload)["input_file"] == str(input_file)
        finally:
            target.dispose()
    finally:
        engine.dispose()
