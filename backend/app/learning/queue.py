"""Durable idempotent jobs with fenced claims, bounded retries and recovery."""

import json
import shutil
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from ..domain import utcnow
from ..forward.schema import TrainingControl
from ..valuation import aware
from .schema import LearningJob, LearningState
from .storage import LearningRejected, digest, event, transaction


class JobQueue:
    def __init__(self, engine, sessions, settings, clock=utcnow):
        self.engine, self.sessions, self.settings, self.now = engine, sessions, settings, clock

    def tx(self):
        return transaction(self.engine, self.sessions)

    def enqueue(self, league, payload, actor="scheduler"):
        if league not in {"NFL", "NBA"}:
            raise LearningRejected("NFL or NBA required")
        key = digest(
            [
                league,
                payload["dataset_version"],
                payload["champion_version"],
                payload.get("champion_generation"),
                payload["configuration"],
                payload.get("code_sha256"),
            ]
        )
        with self.tx() as s:
            prior = s.get(LearningJob, key)
            if prior:
                return self.describe(prior)
            if s.scalar(
                select(LearningJob).where(
                    LearningJob.league == league, LearningJob.status.in_(["queued", "running"])
                )
            ):
                raise LearningRejected("A training job is already queued or running for this league")
            job = LearningJob(
                id=key,
                league=league,
                created_at=self.now(),
                status="queued",
                not_before=self.now(),
                attempts=0,
                payload=json.dumps(payload),
            )
            s.add(job)
            event(
                s,
                self.now(),
                "training_queued",
                league,
                actor=actor,
                job_id=key,
                dataset_version=payload["dataset_version"],
            )
            return self.describe(job)

    def claim(self, owner):
        now = self.now()
        with self.tx() as s:
            # A stale attempt may still have a child process. Each new attempt
            # uses a different token/directory; stale output cannot be committed.
            for row in s.scalars(
                select(LearningJob)
                .where(LearningJob.status == "running", LearningJob.lease_until <= now)
                .with_for_update()
            ):
                row.status = "failed" if row.attempts >= self.settings.learning_max_attempts else "queued"
                row.owner, row.token = None, None
                row.not_before = now
                row.error = "Interrupted training lease expired; previous output fenced"
                event(s, now, "training_recovered", row.league, job_id=row.id)
            # One local resource slot even across independent queue instances.
            training = s.get(TrainingControl, 1)
            research = s.get(LearningState, 1)
            if (training is not None and not training.enabled) or (
                research is not None and not research.enabled
            ):
                return None
            directory = Path(self.settings.research_directory).resolve()
            while not directory.exists():
                directory = directory.parent
            if shutil.disk_usage(directory).free < self.settings.learning_min_free_disk_mib * 1048576:
                return None
            if s.scalar(select(LearningJob.id).where(LearningJob.status == "running")):
                return None
            row = s.scalar(
                select(LearningJob)
                .where(LearningJob.status == "queued", LearningJob.not_before <= now)
                .order_by(LearningJob.created_at, LearningJob.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            row.status, row.owner, row.token = "running", owner, str(uuid.uuid4())
            row.attempts += 1
            row.started_at = now
            row.lease_until = now + timedelta(seconds=self.settings.learning_training_timeout_seconds + 60)
            event(s, now, "training_started", row.league, job_id=row.id, attempt=row.attempts)
            return self.describe(row)

    def finish(self, job_id, token, result=None, error_type=None, interrupted=False):
        with self.tx() as s:
            row = s.get(LearningJob, job_id)
            if (
                not row
                or row.status != "running"
                or row.token != token
                or aware(row.lease_until) <= self.now()
            ):
                raise LearningRejected("Stale training result cannot commit")
            if result is not None:
                row.status, row.result, row.completed_at = "completed", json.dumps(result), self.now()
                row.error = None
            else:
                row.status = "queued" if row.attempts < self.settings.learning_max_attempts else "failed"
                row.error = "Training " + (error_type or "interrupted") + "; see sanitized research history"
                row.not_before = self.now() + timedelta(seconds=min(3600, 60 * 2 ** max(0, row.attempts - 1)))
                if row.status == "failed":
                    row.completed_at = self.now()
            event(s, self.now(), "training_" + row.status, row.league, job_id=row.id, error_type=error_type)
            row.owner, row.token, row.lease_until = None, None, None
            return self.describe(row)

    @staticmethod
    def describe(row):
        return {
            "id": row.id,
            "league": row.league,
            "status": row.status,
            "created_at": aware(row.created_at).isoformat(),
            "attempts": row.attempts,
            "token": row.token,
            "not_before": aware(row.not_before).isoformat(),
            "payload": json.loads(row.payload),
            "error": row.error,
            "result": json.loads(row.result) if row.result else None,
        }
