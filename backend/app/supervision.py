"""Persist a fail-closed halt before asking the external supervisor for a clean restart."""

import asyncio
import os
import signal

from .operations import structured_log


class WorkerSupervisor:
    def __init__(self, workers, learning, settings, request_restart=None):
        self.workers, self.learning, self.settings = workers, learning, settings
        self.request_restart = request_restart or (lambda: os.kill(os.getpid(), signal.SIGTERM))

    async def check(self):
        heartbeat = self.workers.tasks.get("heartbeat")
        lost = not self.learning.running or heartbeat is None or heartbeat.done()
        if not lost:
            return False
        controller = self.workers.controller
        controller.latch_halt()
        try:
            # Do not lose an in-memory emergency latch by restarting while the DB is down.
            await asyncio.to_thread(controller.paper.halt)
            await asyncio.to_thread(
                controller.disable, "Worker failure: halt persisted before supervised restart"
            )
        except Exception as exc:
            structured_log("supervision_waiting_for_database", error_type=type(exc).__name__)
            return False
        structured_log(
            "worker_supervisor_restart", reason="Worker ownership or heartbeat lost; halt persisted"
        )
        self.request_restart()
        return True

    async def run(self):
        while True:
            await asyncio.sleep(self.settings.worker_supervision_seconds)
            if await self.check():
                return
