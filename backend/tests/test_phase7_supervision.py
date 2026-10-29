"""Synthetic faults; no real process signals or original-account changes."""

from decimal import Decimal
from types import SimpleNamespace

from app.config import Settings
from app.operations import BotController
from app.paper import PaperEngine
from app.supervision import WorkerSupervisor


async def test_supervision_preserves_halt_before_restart_and_ignores_research_pause(durable_db):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, Decimal(1000))
    cfg = Settings(_env_file=None)
    controller = BotController(paper, cfg)
    controller.claim()
    controller.set_enabled(True)
    learning = SimpleNamespace(running=True, enabled=False)
    calls = []
    workers = SimpleNamespace(controller=controller, tasks={"heartbeat": SimpleNamespace(done=lambda: False)})
    supervisor = WorkerSupervisor(workers, learning, cfg, lambda: calls.append("SYNTHETIC-RESTART-ONLY"))
    try:
        assert not await supervisor.check() and not calls
        learning.running = False
        assert await supervisor.check() and len(calls) == 1
        assert paper.portfolio()["halted"] and not controller.status()["enabled"]
    finally:
        controller.release()


async def test_supervision_never_loses_unpersisted_latch_during_database_outage(durable_db, monkeypatch):
    engine, sessions = durable_db
    paper = PaperEngine(engine, sessions, Decimal(1000))
    cfg = Settings(_env_file=None)
    controller = BotController(paper, cfg)
    controller.claim()
    calls = []
    supervisor = WorkerSupervisor(
        SimpleNamespace(controller=controller, tasks={}),
        SimpleNamespace(running=False),
        cfg,
        lambda: calls.append("SYNTHETIC-RESTART-ONLY"),
    )
    halt = paper.halt

    def fail():
        raise RuntimeError("SYNTHETIC DB FAILURE")

    monkeypatch.setattr(paper, "halt", fail)
    assert not await supervisor.check() and not calls and controller.emergency_latched
    monkeypatch.setattr(paper, "halt", halt)
    try:
        assert await supervisor.check() and len(calls) == 1 and paper.portfolio()["halted"]
    finally:
        controller.release()
