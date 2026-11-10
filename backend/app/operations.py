"""Persisted automatic PAPER authority, fenced by the ledger's financial mutex."""

import json
import logging
import uuid
from datetime import timedelta

from sqlalchemy import select

from .database import Account, Audit, BotState, PaperAttempt
from .paper import RiskRejected
from .valuation import aware


def structured_log(event, **fields):
    # Never log exceptions, request URLs, headers, or provider payloads.
    logging.getLogger("paper.operations").warning(json.dumps({"event": event, **fields}))


def cancel_pending(session, now, reason, owner=None):
    query = select(PaperAttempt).where(PaperAttempt.status == "pending")
    if owner:
        query = query.where(PaperAttempt.owner == owner)
    for attempt in session.scalars(query):
        attempt.status, attempt.reason, attempt.completed_at = "cancelled", reason, now


def revoke(session, now, reason):
    row = session.get(BotState, 1)
    if row:
        row.enabled, row.generation, row.reason = False, row.generation + 1, reason
    cancel_pending(session, now, reason)


class BotController:
    def __init__(self, paper, settings):
        self.paper, self.settings = paper, settings
        self.owner = str(uuid.uuid4())
        self.blocked = True
        self.emergency_latched = False

    def latch_halt(self):
        self.blocked, self.emergency_latched = True, True

    def claim(self):
        self.blocked = True
        now = self.paper.now()
        with self.paper.transaction() as session:
            row = session.get(BotState, 1)
            if (
                row
                and row.owner
                and row.owner != self.owner
                and row.lease_until
                and aware(row.lease_until) > now
            ):
                raise RiskRejected("Another backend holds the paper-worker lease; use one server process")
            if row is None:
                row = BotState(id=1, generation=0, interval=self.settings.scan_interval_seconds)
                session.add(row)
            row.enabled, row.generation = False, row.generation + 1
            row.owner, row.heartbeat = self.owner, now
            row.lease_until = now + timedelta(seconds=self.settings.worker_lease_seconds)
            row.reason = "Backend startup: automatic paper trading OFF; explicit START required"
            cancel_pending(session, now, "Backend restarted; pending paper request cancelled")
            session.add(Audit(timestamp=now, action="paper_bot_startup", detail=row.reason))

    def heartbeat(self):
        now = self.paper.now()
        with self.paper.transaction() as session:
            row = session.get(BotState, 1)
            if not row or row.owner != self.owner:
                raise RiskRejected("Paper worker ownership lost")
            if aware(row.lease_until) <= now:
                revoke(session, now, "Worker lease expired; explicit START required")
            if self.blocked and row.enabled:
                revoke(session, now, "Worker authority revoked; explicit START required")
            if self.emergency_latched and not session.get(Account, 1).halted:
                session.get(Account, 1).halted = True
                revoke(session, now, "Emergency/risk halt restored after database recovery")
            row.heartbeat = now
            row.lease_until = now + timedelta(seconds=self.settings.worker_lease_seconds)

    def set_enabled(self, enabled, interval=None):
        if enabled and self.emergency_latched:
            raise RiskRejected("Emergency/risk halt active; explicit paper reset required")
        if not enabled:
            self.blocked = True
        # Persist valuation halts before rejecting a START.
        self.paper.portfolio()
        now = self.paper.now()
        with self.paper.transaction() as session:
            row = session.get(BotState, 1)
            if not row or (enabled and row.owner != self.owner):
                raise RiskRejected("No owned paper worker; restart backend safely")
            if enabled:
                if session.get(Account, 1).halted:
                    raise RiskRejected(
                        "Emergency/risk halt active; explicit paper reset required before START"
                    )
                if not self.settings.background_workers_enabled or aware(row.lease_until) <= now:
                    raise RiskRejected("A healthy background worker is required")
                if not row.enabled:
                    row.generation += 1
                row.enabled, row.reason = True, "User authorized automatic PAPER trading"
            else:
                revoke(session, now, "User STOP: automatic paper trading OFF")
            if interval is not None and row.owner == self.owner:
                row.interval = interval
            session.add(Audit(timestamp=now, action="paper_bot_control", detail=row.reason))
        self.blocked = not enabled
        return self.status()

    def disable(self, reason="Automatic paper trading OFF"):
        self.blocked = True
        with self.paper.transaction() as session:
            row = session.get(BotState, 1)
            if row and row.owner == self.owner:
                revoke(session, self.paper.now(), reason)

    def authority(self):
        if self.blocked:
            return None
        with self.paper.sessions() as session:
            row = session.get(BotState, 1)
            if row and row.enabled and row.owner == self.owner and aware(row.lease_until) > self.paper.now():
                return self.owner, row.generation
        return None

    def status(self):
        with self.paper.sessions() as session:
            row = session.get(BotState, 1)
            halted = session.get(Account, 1).halted
            alive = bool(
                row
                and row.owner == self.owner
                and row.lease_until
                and aware(row.lease_until) > self.paper.now()
            )
            return {
                "mode": "paper",
                "live_enabled": False,
                "enabled": bool(not self.blocked and alive and row.enabled and not halted),
                "authorized": bool(row and row.enabled),
                "account_halted": halted,
                "worker_alive": alive and self.settings.background_workers_enabled,
                "heartbeat": aware(row.heartbeat) if row and row.heartbeat else None,
                "reason": row.reason if row else "Backend workers not started",
                "scan_interval_seconds": row.interval if row else self.settings.scan_interval_seconds,
                "pending_orders": len(
                    list(session.scalars(select(PaperAttempt).where(PaperAttempt.status == "pending")))
                ),
            }

    def release(self):
        self.blocked = True
        with self.paper.transaction() as session:
            row = session.get(BotState, 1)
            if row and row.owner == self.owner:
                revoke(session, self.paper.now(), "Backend shutdown: automatic paper trading OFF")
                row.owner, row.lease_until = None, self.paper.now()
