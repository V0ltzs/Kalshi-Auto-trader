"""Synthetic replacement owners: STOP is global, START remains fenced."""

from datetime import timedelta
from decimal import Decimal

import pytest
from app.config import Settings
from app.database import BotState, PaperAttempt
from app.domain import utcnow
from app.operations import BotController
from app.paper import PaperEngine, RiskRejected


def test_replaced_controller_can_stop_current_owner_without_changing_ownership(durable_db):
    engine, sessions = durable_db
    clock = [utcnow()]
    paper = PaperEngine(engine, sessions, Decimal(1000), clock=lambda: clock[0])
    cfg = Settings(_env_file=None)
    old = BotController(paper, cfg)
    old.claim()
    clock[0] += timedelta(seconds=cfg.worker_lease_seconds + 1)
    current = BotController(paper, cfg)
    current.claim()
    current.set_enabled(True)  # This disposable synthetic authority never submits an order.
    with paper.transaction() as s:
        s.add(
            PaperAttempt(
                request_id="SYNTHETIC-pending",
                payload='{"scope":"SYNTHETIC-ONLY"}',
                status="pending",
                created_at=clock[0],
                owner=current.owner,
            )
        )
    old.set_enabled(False, interval=cfg.scan_interval_seconds + 30)
    with sessions() as s:
        row = s.get(BotState, 1)
        assert not row.enabled and row.owner == current.owner
        assert row.interval == cfg.scan_interval_seconds
        assert s.get(PaperAttempt, "SYNTHETIC-pending").status == "cancelled"
    assert current.authority() is None
    with pytest.raises(RiskRejected, match="owned paper worker"):
        old.set_enabled(True)
    paper.halt()
    assert paper.portfolio()["halted"] and not paper.history()
    old.set_enabled(False)
    assert paper.portfolio()["halted"]
    current.release()
