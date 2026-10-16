"""Durable authorization; all transitions share the paper ledger's database lock."""

from uuid import uuid4

from sqlalchemy import select

from .database import Account, Audit, TradingControl
from .domain import utcnow
from .paper import RiskRejected
from .valuation import aware


class TradingController:
    def __init__(self, paper):
        self.paper = paper
        self.owner = uuid4().hex
        with paper.transaction() as session:
            state = session.get(TradingControl, 1)
            if state is None:
                state = TradingControl(id=1, generation=0)
                session.add(state)
            state.generation += 1
            state.owner, state.enabled = self.owner, False
            state.heartbeat = utcnow()
            state.changed_at = utcnow()
            session.add(Audit(timestamp=utcnow(), action="auto_restart_off", detail=self.owner))

    def ticket(self):
        with self.paper.sessions() as session:
            state = session.get(TradingControl, 1)
            return (self.owner, state.generation)

    def change(self, enabled):
        with self.paper.transaction() as session:
            state = session.get(TradingControl, 1)
            if enabled and state.owner != self.owner:
                raise RiskRejected("Worker replaced by a new backend; restart this process")
            if enabled:
                account = session.get(Account, 1)
                snap = self.paper.snapshot(session, account)
                if snap["halted"] or not snap["marks_complete"] or not snap["correlation_complete"]:
                    raise RiskRejected("Emergency halt or incomplete portfolio; explicit recovery required")
                if (utcnow() - aware(state.heartbeat)).total_seconds() > 30:
                    raise RiskRejected("Worker heartbeat is stale")
            # Repeated START is idempotent. Every STOP invalidates prepared orders.
            if not enabled or not state.enabled:
                state.generation += 1
            state.enabled = enabled
            state.changed_at = utcnow()
            session.add(
                Audit(
                    timestamp=utcnow(),
                    action="auto_start" if enabled else "auto_stop",
                    detail="Paper only; positions retained",
                )
            )
        return self.status()

    def beat(self):
        with self.paper.transaction() as session:
            state = session.get(TradingControl, 1)
            if state.owner != self.owner:
                return False
            # An overdue worker must not resume its prior authorization.
            if (utcnow() - aware(state.heartbeat)).total_seconds() > 30:
                state.enabled = False
                state.generation += 1
            state.heartbeat = utcnow()
            return True

    def status(self):
        with self.paper.sessions() as session:
            state = session.get(TradingControl, 1)
            alive = (
                state.owner == self.owner and 0 <= (utcnow() - aware(state.heartbeat)).total_seconds() <= 30
            )
            account = session.get(Account, 1)
            return {
                "enabled": bool(state.enabled and alive and not account.halted),
                "authorized": state.enabled,
                "generation": state.generation,
                "heartbeat": state.heartbeat,
                "worker_healthy": alive,
                "changed_at": state.changed_at,
                "mode": "paper",
                "live_enabled": False,
            }

    def events(self, limit=30):
        with self.paper.sessions() as session:
            return [
                {"timestamp": row.timestamp, "action": row.action, "detail": row.detail}
                for row in session.scalars(select(Audit).order_by(Audit.id.desc()).limit(limit))
            ]
