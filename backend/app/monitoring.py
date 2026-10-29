"""Read-only operational evidence. Unknown signals are unavailable, never healthy by default."""

import json
import os
import resource
import shutil
import time
from pathlib import Path

from sqlalchemy import func, select, text

from .domain import utcnow
from .forward.schema import MaintenanceRun
from .learning.schema import LearningJob
from .valuation import aware


class Monitoring:
    def __init__(self, engine, sessions, workers, learning, forecasts, sports, scanner, forward, evaluation):
        (
            self.engine,
            self.sessions,
            self.workers,
            self.learning,
            self.forecasts,
            self.sports,
            self.scanner,
            self.forward,
            self.evaluation,
        ) = (engine, sessions, workers, learning, forecasts, sports, scanner, forward, evaluation)

    def report(self):
        started = time.perf_counter()
        base = {
            "status": "critical",
            "observed_at": utcnow(),
            "mode": "paper",
            "live_enabled": False,
            "database": {"healthy": False, "backend": self.engine.dialect.name, "latency_ms": None},
            "workers": None,
            "research": None,
            "paper": None,
            "providers": None,
            "models": None,
            "forward": None,
            "comparisons": None,
            "backup": None,
            "restoration": None,
            "resources": None,
            "alerts": [],
        }
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                revisions = list(
                    conn.execute(text("SELECT revision FROM schema_migrations ORDER BY revision")).scalars()
                )
            base["database"] = {
                "healthy": True,
                "backend": self.engine.dialect.name,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                "revisions": revisions,
            }
        except Exception:
            base["alerts"] = [
                {
                    "severity": "critical",
                    "message": "Database unavailable; execution controls fail closed",
                    "action": "Check the database service and private connection configuration; preserve the emergency halt",
                }
            ]
            return base
        alerts = []
        try:
            paper = self.workers.controller.status()
            workers = self.workers.status()
            learning = self.learning.status()
            base.update(
                paper=paper,
                workers=workers,
                research={
                    k: learning[k]
                    for k in [
                        "enabled",
                        "training_enabled",
                        "worker_alive",
                        "heartbeat",
                        "last_collection",
                        "next_evaluation",
                        "job_totals",
                        "error",
                    ]
                },
            )
            if not paper["worker_alive"] or not learning["worker_alive"]:
                alerts.append(
                    {
                        "severity": "warning",
                        "message": "One or more background workers are not running",
                        "action": "Check the single backend supervisor, lease ownership and worker errors",
                    }
                )
            if learning["error"] or workers["degraded"]:
                alerts.append(
                    {
                        "severity": "critical",
                        "message": "Worker failure requires review",
                        "action": "Inspect sanitized job history; leave paper OFF and halts intact",
                    }
                )
            feeds = self.sports.store.status()["feeds"]
            latest = {}
            for feed in feeds:
                latest.setdefault(feed["source"], feed)
            sources = [
                f"{provider}-{league}"
                for provider in ["public-history", "public-stats", "sportsdataio", "the-odds-api"]
                for league in ["NFL", "NBA"]
            ]
            providers = []
            now = utcnow()
            for source in sources:
                item = latest.get(source)
                at = item.get("observed_at") if item else None
                if isinstance(at, str):
                    from datetime import datetime

                    at = datetime.fromisoformat(at)
                fresh = at is not None and 0 <= (now - aware(at)).total_seconds() <= (
                    900 if source.startswith("the-odds") else 86400
                )
                status = (
                    "unavailable"
                    if not item
                    else "BLOCKED"
                    if item["status"] != "ok"
                    else "ok"
                    if fresh
                    else "stale"
                )
                providers.append(
                    {
                        "source": source,
                        "status": status,
                        "last_check": at,
                        "quota": item.get("quota") if item else None,
                        "retry_at": item.get("retry_at") if item else None,
                        "reason": item.get("error")
                        if item
                        else "No observation; credentials/entitlement not verified",
                    }
                )
            providers.append(
                {
                    "source": "Kalshi public books",
                    "status": "ok"
                    if self.scanner.last_success
                    and 0 <= (now - self.scanner.last_success).total_seconds() < 180
                    else "unavailable",
                    "last_check": self.scanner.last_success,
                    "quota": None,
                    "retry_at": None,
                    "reason": self.scanner.error,
                }
            )
            base["providers"] = providers
            if any(p["status"] != "ok" for p in providers):
                alerts.append(
                    {
                        "severity": "warning",
                        "message": "Provider access or freshness is incomplete",
                        "action": "Review quota/production entitlement and last check; missing data cannot qualify trades",
                    }
                )
            base["models"] = {}
            for league in ["NFL", "NBA"]:
                current = self.learning.registry.current(league)
                valid = False
                if current:
                    try:
                        self.learning.registry.load(current["version"])
                        with self.forecasts.lock:
                            valid = (
                                league in self.forecasts.models
                                and self.forecasts.metadata[league]["model_version"] == current["version"]
                            )
                    except Exception:
                        pass
                base["models"][league] = {"version": current["version"] if current else None, "ready": valid}
            if not all(m["ready"] for m in base["models"].values()):
                alerts.append(
                    {
                        "severity": "critical",
                        "message": "A champion model is missing, corrupt or not loaded",
                        "action": "Restore trusted matching DB/artifacts; never train or promote a replacement during recovery",
                    }
                )
            base["forward"] = self.forward.counts()
            base["comparisons"] = self.evaluation.reports()
            with self.sessions() as s:
                for kind, field in [("backup", "backup"), ("restore", "restoration")]:
                    row = s.scalar(
                        select(MaintenanceRun)
                        .where(MaintenanceRun.kind == kind)
                        .order_by(MaintenanceRun.at.desc())
                        .limit(1)
                    )
                    base[field] = (
                        {"at": aware(row.at), "status": row.status, **json.loads(row.payload)}
                        if row
                        else None
                    )
                job = s.scalar(
                    select(LearningJob)
                    .where(LearningJob.completed_at.is_not(None))
                    .order_by(LearningJob.completed_at.desc())
                    .limit(1)
                )
                oldest = s.scalar(
                    select(func.min(LearningJob.created_at)).where(LearningJob.status == "queued")
                )
            if not base["backup"] or not base["restoration"]:
                alerts.append(
                    {
                        "severity": "warning",
                        "message": "Backup or restoration evidence unavailable",
                        "action": "Stop this backend safely, run a private backup, then verify restoration on an isolated database",
                    }
                )
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            try:
                resident = (
                    int(Path("/proc/self/statm").read_text().split()[1])
                    * os.sysconf("SC_PAGE_SIZE")
                    / 1048576
                )
            except (OSError, ValueError, IndexError):
                resident = None
            base["resources"] = {
                "disk_free_mib": shutil.disk_usage(self.learning.settings.research_directory).free / 1048576,
                "resident_mib": resident,
                "peak_mib": peak,
                "last_ingestion_ms": self.sports.last_refresh_ms,
                "last_ledger_capture_ms": self.forward.last_capture_ms,
                "last_prediction_ms": self.forecasts.last_prediction_ms,
                "last_training_seconds": (aware(job.completed_at) - aware(job.started_at)).total_seconds()
                if job and job.started_at
                else None,
                "oldest_queued_at": aware(oldest) if oldest else None,
                "limits": {
                    "training_cpu_threads": 2,
                    "training_timeout_seconds": self.learning.settings.learning_training_timeout_seconds,
                },
            }
            if base["resources"]["disk_free_mib"] < self.learning.settings.learning_min_free_disk_mib:
                alerts.append(
                    {
                        "severity": "critical",
                        "message": "Artifact disk capacity is below the training safety floor",
                        "action": "New training claims are blocked. Preserve records and verified backups; free only owned temporary/build data or expand storage",
                    }
                )
        except Exception:
            alerts.append(
                {
                    "severity": "critical",
                    "message": "Operational snapshot incomplete",
                    "action": "Check database connectivity and worker history; unavailable signals are not healthy",
                }
            )
        base["alerts"] = alerts
        base["status"] = (
            "critical"
            if any(a["severity"] == "critical" for a in alerts)
            else "warning"
            if alerts
            else "healthy"
        )
        return base
