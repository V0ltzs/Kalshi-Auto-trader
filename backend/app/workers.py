"""Browser-independent, bounded, monitored paper jobs; boot always defaults OFF."""

import asyncio
import json

from sqlalchemy import select

from .database import Audit, WorkerHealth
from .operations import structured_log
from .valuation import aware


class WorkerSuite:
    def __init__(self, controller, scanner, settlement, sports, forecasts, settings, provider_refresh=True):
        self.controller, self.scanner, self.settlement = controller, scanner, settlement
        self.sports, self.forecasts, self.settings = sports, forecasts, settings
        self.paper, self.provider_refresh = controller.paper, provider_refresh
        self.tasks, self.wakes, self.running = {}, {}, False
        self.forward = self.forward_evaluation = None

    def start(self):
        self.controller.claim()
        self.scanner.managed = True
        self.scanner.book_budget = self.settings.book_snapshots_per_cycle
        self.scanner.interval = self.controller.status()["scan_interval_seconds"]
        if not self.settings.background_workers_enabled:
            return
        self.running = True
        self.scanner.start()
        for name, operation, interval, timeout in [
            ("heartbeat", self.pulse, self.settings.worker_heartbeat_seconds, 10),
            ("analysis", self.analyze, lambda: self.scanner.interval, 600),
            ("maintenance", self.maintain, self.settings.maintenance_interval_seconds, 180),
            ("sports_data", self.refresh_sports, self.settings.public_data_refresh_seconds, 900),
        ]:
            self.wakes[name] = asyncio.Event()
            self.tasks[name] = asyncio.create_task(
                self.loop(name, operation, interval, timeout), name="paper-" + name
            )

    def update(self, name, phase, error=None):
        with self.paper.transaction() as session:
            row = session.get(WorkerHealth, name)
            if row is None:
                row = WorkerHealth(
                    name=name,
                    owner=self.controller.owner,
                    heartbeat=self.paper.now(),
                    failures=0,
                    phase=phase,
                )
                session.add(row)
            elif row.owner != self.controller.owner:
                row.owner, row.failures, row.error, row.last_success = self.controller.owner, 0, None, None
            row.heartbeat, row.phase = self.paper.now(), phase
            if error:
                row.failures += 1
                row.error = type(error).__name__ + ": verification failed; bounded retry scheduled"
                session.add(
                    Audit(
                        timestamp=self.paper.now(),
                        action="worker_failure",
                        detail=json.dumps({"worker": name, "error_type": type(error).__name__}),
                    )
                )
            elif phase == "sleeping":
                row.last_success, row.failures, row.error = self.paper.now(), 0, None
            return row.failures

    async def loop(self, name, operation, interval, timeout):
        try:
            while self.running:
                failures = 0
                try:
                    self.update(name, "running")
                    await asyncio.wait_for(operation(), timeout)
                    self.update(name, "sleeping")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if name in {"analysis", "maintenance", "heartbeat"}:
                        # Revoke in memory before attempting any failing DB write.
                        self.controller.latch_halt()
                    structured_log("worker_failure", worker=name, error_type=type(exc).__name__)
                    try:
                        failures = self.update(name, "retrying", exc)
                        if name in {"analysis", "maintenance", "heartbeat"}:
                            self.paper.halt()
                            self.controller.disable(name + " verification failed; explicit reset required")
                    except Exception as db_error:
                        structured_log(
                            "database_unavailable", worker=name, error_type=type(db_error).__name__
                        )
                        failures = 1
                cadence = interval() if callable(interval) else interval
                delay = cadence if not failures else min(300, max(cadence, 2 ** min(failures, 7)))
                try:
                    await asyncio.wait_for(self.wakes[name].wait(), delay)
                    self.wakes[name].clear()
                except TimeoutError:
                    pass
        finally:
            try:
                self.update(name, "stopped")
            except Exception:
                pass

    async def stop(self):
        try:
            self.controller.disable("Backend shutdown: automatic paper trading OFF")
        except Exception as exc:
            structured_log("shutdown_database_unavailable", error_type=type(exc).__name__)
        self.running = False
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        self.tasks.clear()
        await self.scanner.stop()
        try:
            self.controller.release()
        except Exception as exc:
            structured_log("release_database_unavailable", error_type=type(exc).__name__)

    def wake(self, name):
        if name in self.wakes:
            self.wakes[name].set()

    async def pulse(self):
        self.controller.heartbeat()
        with self.paper.transaction() as session:
            for row in session.scalars(
                select(WorkerHealth).where(WorkerHealth.owner == self.controller.owner)
            ):
                if row.name in self.tasks and not self.tasks[row.name].done():
                    row.heartbeat = self.paper.now()

    async def analyze(self):
        if self.scanner.running:
            await self.scanner.refresh()

    async def maintain(self):
        if hasattr(self.scanner.client, "get"):
            await self.settlement.reconcile()
        await self.scanner.refresh_marks()
        if self.forward:
            await asyncio.to_thread(self.forward.resolve)
            await asyncio.to_thread(self.forward_evaluation.evaluate)

    async def refresh_sports(self):
        if self.provider_refresh:
            await self.sports.refresh(include_history=True)
            await asyncio.to_thread(self.forecasts.reload)
            self.settlement.update_verified_scores()

    def status(self):
        with self.paper.sessions() as session:
            rows = list(
                session.scalars(select(WorkerHealth).where(WorkerHealth.owner == self.controller.owner))
            )
        workers = [
            {
                "name": r.name,
                "phase": r.phase,
                "heartbeat": aware(r.heartbeat),
                "last_success": aware(r.last_success) if r.last_success else None,
                "consecutive_failures": r.failures,
                "error": r.error,
                "alive": r.name in self.tasks
                and not self.tasks[r.name].done()
                and (self.paper.now() - aware(r.heartbeat)).total_seconds()
                <= self.settings.worker_lease_seconds,
            }
            for r in rows
        ]
        return {
            "running": self.running,
            "degraded": any(not w["alive"] or w["consecutive_failures"] for w in workers),
            "workers": workers,
        }
