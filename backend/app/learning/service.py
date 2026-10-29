"""Browser-independent research scheduler; no financial or promotion authority."""

import asyncio
import hashlib
import json
import os
import signal
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from ..domain import utcnow
from ..forward.schema import TrainingControl
from ..sports.types import Game
from ..valuation import aware
from .data import freeze, record_observation, snapshot
from .queue import JobQueue
from .registry import ModelRegistry, critical_code_sha256
from .schema import (
    Champion,
    LearningCheckpoint,
    LearningEvent,
    LearningJob,
    LearningReport,
    LearningState,
    ModelEntry,
    ShadowObservation,
)
from .storage import LearningRejected, digest, event, immutable_file
from .training import configurations


def model_summary(meta):
    summary = {
        k: meta.get(k)
        for k in [
            "selected_family",
            "dataset_version",
            "feature_version",
            "trained_at",
            "labels_available_through",
            "features",
            "validated",
            "known_limits",
            "patterns",
        ]
    }
    scores = meta.get("pooled_metrics", {})
    summary["pooled_metrics"] = {
        k: scores.get(k) for k in ["accuracy", "brier", "log_loss", "expected_calibration_error", "games"]
    }
    summary["calibration"] = scores.get("reliability", [])
    summary["probability_bands"] = meta.get("probability_ranges", {}).get("bins", [])
    summary["by_season"] = [
        {k: fold.get(k) for k in ["test_seasons", "accuracy", "brier", "log_loss", "games"]}
        for fold in meta.get("walk_forward", [])
    ]
    return summary


def feed_timestamp(value):
    return (
        aware(datetime.fromisoformat(value.replace("Z", "+00:00")))
        if isinstance(value, str)
        else aware(value)
    )


class LearningService:
    def __init__(self, engine, sessions, settings, sports, forecasts, clock=utcnow, refresh_providers=True):
        self.engine, self.sessions, self.settings, self.sports, self.forecasts, self.now = (
            engine,
            sessions,
            settings,
            sports,
            forecasts,
            clock,
        )
        self.root = Path(settings.research_directory).resolve() / "learning"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.registry = ModelRegistry(
            engine, sessions, Path(settings.research_directory) / "models", settings.learning_enabled, clock
        )
        self.registry.bootstrap(forecasts.metadata)
        with self.registry.tx() as s:
            if s.get(TrainingControl, 1) is None:
                s.add(TrainingControl(id=1, enabled=settings.learning_training_enabled))
        self.queue = JobQueue(engine, sessions, settings, clock)
        self.owner = str(uuid.uuid4())
        self.running = False
        self.tasks = []
        self.wake = asyncio.Event()
        self.process = None
        self.active_job = None
        self.shadow_cache = {}
        self.collect_lock = asyncio.Lock()
        self.refresh_providers = refresh_providers
        self.event_loop = None

    def signal_work(self):
        if self.event_loop and self.event_loop.is_running():
            self.event_loop.call_soon_threadsafe(self.wake.set)
        else:
            self.wake.set()

    def claim(self):
        with self.registry.tx() as s:
            state = s.get(LearningState, 1)
            if (
                state.owner
                and state.owner != self.owner
                and state.lease_until
                and aware(state.lease_until) > self.now()
            ):
                raise LearningRejected("Another research worker holds the lease")
            state.owner, state.heartbeat = self.owner, self.now()
            state.lease_until = self.now() + timedelta(
                seconds=max(30, self.settings.learning_poll_seconds * 3)
            )
            event(s, self.now(), "research_worker_started")

    async def start(self):
        if not self.settings.background_workers_enabled:
            return
        self.claim()
        self.event_loop = asyncio.get_running_loop()
        self.running = True
        self.tasks = [
            asyncio.create_task(self.pulse(), name="research-heartbeat"),
            asyncio.create_task(self.loop(), name="research-scheduler"),
        ]

    async def pulse(self):
        while self.running:
            try:
                with self.registry.tx() as s:
                    state = s.get(LearningState, 1)
                    if state.owner != self.owner or aware(state.lease_until) <= self.now():
                        raise LearningRejected("Research worker ownership expired")
                    state.heartbeat = self.now()
                    state.lease_until = self.now() + timedelta(
                        seconds=max(30, self.settings.learning_poll_seconds * 3)
                    )
            except Exception as exc:
                self.failure("heartbeat", type(exc).__name__)
                self.running = False
                if self.process and self.process.returncode is None:
                    await self.terminate_child()
                break
            await asyncio.sleep(min(5, self.settings.learning_poll_seconds))

    def enabled(self):
        with self.sessions() as s:
            return bool(s.get(LearningState, 1).enabled)

    def training_enabled(self):
        with self.sessions() as s:
            return bool(s.get(TrainingControl, 1).enabled)

    def control_training(self, enabled, actor):
        with self.registry.tx() as s:
            s.get(TrainingControl, 1).enabled = enabled
            if enabled:
                s.get(LearningState, 1).evaluated_at = None
            event(s, self.now(), "training_enabled" if enabled else "training_paused", actor=actor)
        self.signal_work()
        return self.status()

    def control(self, enabled, actor):
        with self.registry.tx() as s:
            row = s.get(LearningState, 1)
            if enabled and (not row.lease_until or aware(row.lease_until) <= self.now()):
                raise LearningRejected("A healthy research worker is required")
            row.enabled = enabled
            event(
                s,
                self.now(),
                "research_enabled" if enabled else "research_paused",
                actor=actor,
                note="Current training may finish its safe checkpoint; no champion or paper authority changes",
            )
        self.signal_work()
        return self.status()

    def failure(self, operation, error_type):
        try:
            with self.registry.tx() as s:
                row = s.get(LearningState, 1)
                if row.owner in [self.owner, None]:
                    row.error = f"{operation}: {error_type}; research retry scheduled"
                event(s, self.now(), "research_failure", operation=operation, error_type=error_type)
        except Exception:
            # A database interruption cannot grant financial authority. Supervisor
            # logs retain the failure type; never log exception messages or URLs.
            from ..operations import structured_log

            structured_log("research_database_unavailable", operation=operation, error_type=error_type)

    async def loop(self):
        await asyncio.sleep(1)
        failures = 0
        while self.running:
            delay = self.settings.learning_poll_seconds
            try:
                if self.enabled():
                    await self.tick()
                failures = 0
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.failure("scheduler", type(exc).__name__)
                failures += 1
                delay = max(delay, min(300, 2 ** min(failures, 8)))
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
                self.wake.clear()
            except TimeoutError:
                pass

    async def collect(self, refresh=True):
        async with self.collect_lock:
            if refresh and self.refresh_providers:
                if self.sports.lock.locked():
                    async with self.sports.lock:
                        pass
                feeds = self.sports.store.status()["feeds"]
                recent = {f["source"]: f for f in reversed(feeds) if f["status"] == "ok"}
                if any(
                    name not in recent
                    or not 0
                    <= (self.now() - feed_timestamp(recent[name]["observed_at"])).total_seconds()
                    < self.settings.learning_collect_seconds
                    for name in ["public-history-NFL", "public-history-NBA"]
                ):
                    await self.sports.refresh(include_history=True)
                    self.forecasts.reload()
            results = {}
            for league in ["NFL", "NBA"]:
                for kind in ["game", "stats", "injury", "odds"]:
                    records = self.sports.store.records(kind, league)
                    # Small committed batches make restart recovery idempotent.
                    for i in range(0, len(records), 500):
                        with self.registry.tx() as s:
                            for obj in records[i : i + 500]:
                                record_observation(s, kind, obj, "normalized-store-" + league, self.now())
                        await asyncio.sleep(0)
                games, meta = await asyncio.to_thread(snapshot, self.sessions, league, self.now())
                ids = [g.game_id for g in games]
                with self.registry.tx() as s:
                    cp = s.get(LearningCheckpoint, league)
                    if cp is None:
                        baseline_ids = self.baseline_ids(league, ids)
                        cp = LearningCheckpoint(
                            league=league,
                            dataset_version=meta["dataset_version"],
                            available_games=len(ids),
                            new_games=0,
                            trained_game_ids=json.dumps(baseline_ids),
                            collected_at=self.now(),
                            payload="{}",
                        )
                        s.add(cp)
                    cp.dataset_version, cp.available_games, cp.collected_at = (
                        meta["dataset_version"],
                        len(ids),
                        self.now(),
                    )
                    cp.new_games = len(set(ids) - set(json.loads(cp.trained_game_ids)))
                    cp.payload = json.dumps(
                        {k: v for k, v in meta.items() if k != "observations"} | {"current_game_ids": ids}
                    )
                    results[league] = {
                        "games": len(ids),
                        "new_games": cp.new_games,
                        "dataset_version": cp.dataset_version,
                        "gaps": meta["gaps"],
                    }
            with self.registry.tx() as s:
                state = s.get(LearningState, 1)
                state.collected_at = self.now()
                state.error = None
                event(s, self.now(), "data_checkpoint_completed", counts=results)
            return results

    def baseline_ids(self, league, fallback):
        state = self.registry.current(league)
        if not state:
            return fallback
        _, meta = self.registry.load(state["version"])
        ref = meta.get("training_input")
        if not ref:
            return fallback
        raw = (self.registry.directory / ref["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise LearningRejected("Champion frozen baseline input is corrupt")
        return [Game.model_validate_json(line).game_id for line in raw.splitlines() if line.strip()]

    def schedule(self, league, actor="scheduler", manual=False):
        if not self.training_enabled():
            raise LearningRejected(
                "Training is paused; research collection and paper authority are independent"
            )
        current = self.registry.current(league)
        if current is None:
            raise LearningRejected("Restore a trusted champion before challenger research")
        with self.sessions() as s:
            cp = s.get(LearningCheckpoint, league)
        if cp is None:
            raise LearningRejected("Collect a valid data checkpoint before training")
        minimum = (
            self.settings.learning_min_new_games_nfl
            if league == "NFL"
            else self.settings.learning_min_new_games_nba
        )
        if not manual and cp.new_games < minimum:
            return {
                "status": "insufficient_new_data",
                "league": league,
                "new_games": cp.new_games,
                "required": minimum,
            }
        games, meta = snapshot(self.sessions, league, self.now())
        config = configurations(league)
        if len(games) < config["block_games"] * 6:
            raise LearningRejected("Insufficient complete chronological data for bounded training")
        if meta["gaps"].get("conflicting_final_scores"):
            raise LearningRejected("Conflicting final results require review before training")
        path, sha = freeze(self.root / "datasets", games, meta)
        payload = {
            "dataset_version": meta["dataset_version"],
            "input_file": str(path),
            "input_sha256": sha,
            "champion_version": current["version"],
            "champion_generation": current["generation"],
            "cutoff": meta["cutoff"],
            "configuration": config,
            "code_sha256": critical_code_sha256(),
            "game_ids": [g.game_id for g in games],
        }
        job = self.queue.enqueue(league, payload, actor)
        with self.registry.tx() as s:
            cp = s.get(LearningCheckpoint, league)
            cp.last_scheduled_version = meta["dataset_version"]
        self.signal_work()
        return {k: job[k] for k in ["id", "league", "status", "created_at", "attempts"]}

    async def tick(self):
        if not self.enabled():
            return
        with self.sessions() as s:
            state = s.get(LearningState, 1)
        now = self.now()
        if state.owner != self.owner or not state.lease_until or aware(state.lease_until) <= now:
            raise LearningRejected("Research ownership lost")
        if (
            state.collected_at is None
            or (now - aware(state.collected_at)).total_seconds() >= self.settings.learning_collect_seconds
        ):
            await self.collect()
        if (
            state.researched_at is None
            or (now - aware(state.researched_at)).total_seconds() >= self.settings.learning_daily_seconds
        ):
            from .shadow import evaluate_ready

            await asyncio.to_thread(evaluate_ready, self)
            self.daily_report()
        if (
            state.evaluated_at is None
            or (now - aware(state.evaluated_at)).total_seconds() >= self.settings.learning_review_seconds
        ):
            for league in ["NFL", "NBA"]:
                try:
                    await asyncio.to_thread(self.schedule, league)
                except LearningRejected:
                    pass
            with self.registry.tx() as s:
                s.get(LearningState, 1).evaluated_at = now
        if self.enabled() and self.training_enabled():
            job = self.queue.claim(self.owner)
            if job:
                await self.run_job(job)

    def daily_report(self):
        with self.sessions() as s:
            checkpoints = [
                {
                    "league": c.league,
                    "new_games": c.new_games,
                    "available_games": c.available_games,
                    "dataset_version": c.dataset_version,
                }
                for c in s.scalars(select(LearningCheckpoint))
            ]
            counts = {
                status: s.scalar(
                    select(func.count()).select_from(LearningJob).where(LearningJob.status == status)
                )
                for status in ["queued", "running", "completed", "failed"]
            }
        report = {
            "at": self.now().isoformat(),
            "checkpoints": checkpoints,
            "jobs": counts,
            "analytics": self.analytics_counts(),
            "profitability_supported": False,
            "note": "Daily research summary; historical metrics and forward paired evidence remain distinct",
        }
        with self.registry.tx() as s:
            s.add(
                LearningReport(
                    id=digest(report),
                    created_at=self.now(),
                    league="ALL",
                    kind="daily",
                    payload=json.dumps(report),
                )
            )
            s.get(LearningState, 1).researched_at = self.now()

    async def run_job(self, job):
        payload = job["payload"]
        self.active_job = job
        directory = self.root / "jobs" / job["id"] / job["token"]
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        request = {
            **payload,
            "job_id": job["id"],
            "attempt_token": job["token"],
            "league": job["league"],
            "timeout_seconds": self.settings.learning_training_timeout_seconds,
        }
        immutable_file(directory / "request.json", json.dumps(request, sort_keys=True).encode())
        env = dict(os.environ)
        for name in ["CONTROL_TOKEN", "SPORTSDATAIO_API_KEY", "ODDS_API_KEY"]:
            env.pop(name, None)
        env.update(OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2")
        try:
            self.process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "app.learning.training",
                "--request",
                str(directory / "request.json"),
                "--output",
                str(directory / "models"),
                cwd=directory,
                env=env,
                start_new_session=True,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(self.process.wait(), self.settings.learning_training_timeout_seconds)
            if self.process.returncode != 0:
                raise LearningRejected("Offline training subprocess failed")
            result = json.loads((directory / "result.json").read_text())
            if not self.running:
                raise LearningRejected("Research process stopped before model publication")
            self.registry.register(
                job["league"],
                job["id"],
                directory / "models",
                result["candidates"],
                payload["champion_version"],
                token=job["token"],
                result=result,
            )
        except asyncio.CancelledError:
            await self.terminate_child()
            self.queue.finish(job["id"], job["token"], error_type="Interrupted", interrupted=True)
            raise
        except Exception as exc:
            await self.terminate_child()
            try:
                self.queue.finish(job["id"], job["token"], error_type=type(exc).__name__)
            except LearningRejected:
                pass
            self.failure("training", type(exc).__name__)
        finally:
            self.process = None
            self.active_job = None

    async def terminate_child(self):
        if self.process is None or self.process.returncode is not None:
            return
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(self.process.wait(), 2)
        except TimeoutError:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await self.process.wait()

    async def stop(self):
        self.running = False
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []
        await self.terminate_child()
        with self.registry.tx() as s:
            state = s.get(LearningState, 1)
            if state.owner == self.owner:
                state.owner, state.lease_until = None, None
                event(s, self.now(), "research_worker_stopped")

    def record_shadow(self, market, forecast, paper):
        try:
            if not self.enabled():
                return
            from .shadow import record_shadow

            record_shadow(self, market, forecast, paper)
        except Exception as exc:
            self.failure("shadow", type(exc).__name__)

    def status(self):
        with self.sessions() as s:
            state = s.get(LearningState, 1)
            checkpoints = [
                {
                    "league": c.league,
                    "games": c.available_games,
                    "new_games": c.new_games,
                    "dataset_version": c.dataset_version,
                    "collected_at": aware(c.collected_at),
                }
                for c in s.scalars(select(LearningCheckpoint))
            ]
            jobs = [
                {k: v for k, v in self.queue.describe(j).items() if k not in ["payload", "token"]}
                for j in s.scalars(select(LearningJob).order_by(LearningJob.created_at.desc()).limit(50))
            ]
            models = [
                {
                    "version": r.version,
                    "league": r.league,
                    "status": r.status,
                    "origin": "challenger" if r.job_id else "champion_bootstrap",
                    "created_at": aware(r.created_at),
                    "metadata": model_summary(json.loads(r.metadata_json)),
                    "evidence": json.loads(r.evidence),
                }
                for r in s.scalars(
                    select(ModelEntry)
                    .where(
                        ModelEntry.version.in_(
                            select(ModelEntry.version)
                            .order_by(ModelEntry.created_at.desc())
                            .limit(100)
                            .correlate(None)
                        )
                        | ModelEntry.version.in_(select(Champion.version))
                    )
                    .order_by(ModelEntry.created_at.desc())
                )
            ]
            events = [
                {
                    "id": e.id,
                    "at": aware(e.at),
                    "action": e.action,
                    "league": e.league,
                    "version": e.version,
                    "actor": e.actor,
                    "details": json.loads(e.payload),
                }
                for e in s.scalars(select(LearningEvent).order_by(LearningEvent.id.desc()).limit(100))
            ]
            shadows = s.scalar(select(func.count()).select_from(ShadowObservation))
            totals = {
                status: s.scalar(
                    select(func.count()).select_from(LearningJob).where(LearningJob.status == status)
                )
                for status in ["queued", "running", "completed", "failed"]
            }
            promotions = s.scalar(
                select(func.count())
                .select_from(LearningEvent)
                .where(LearningEvent.action == "promotion_approved")
            )
            recommendations = s.scalar(
                select(func.count())
                .select_from(LearningEvent)
                .where(LearningEvent.action == "promotion_recommended")
            )
            daily = [
                json.loads(r.payload)
                for r in s.scalars(
                    select(LearningReport)
                    .where(LearningReport.kind == "daily")
                    .order_by(LearningReport.created_at.desc())
                    .limit(3650)
                )
            ]
            champion_history = [
                {
                    "at": aware(e.at),
                    "league": e.league,
                    "version": e.version,
                    "action": e.action,
                    "scores": model_summary(json.loads(m.metadata_json))["pooled_metrics"],
                }
                for e, m in s.execute(
                    select(LearningEvent, ModelEntry)
                    .join(ModelEntry, ModelEntry.version == LearningEvent.version)
                    .where(
                        LearningEvent.action.in_(
                            ["champion_bootstrap", "promotion_approved", "rollback_approved"]
                        )
                    )
                    .order_by(LearningEvent.id.desc())
                    .limit(1000)
                )
            ]
        return {
            "enabled": state.enabled,
            "training_enabled": self.training_enabled(),
            "worker_alive": bool(state.owner and state.lease_until and aware(state.lease_until) > self.now()),
            "heartbeat": aware(state.heartbeat) if state.heartbeat else None,
            "last_collection": aware(state.collected_at) if state.collected_at else None,
            "last_daily_research": aware(state.researched_at) if state.researched_at else None,
            "next_evaluation": aware(state.evaluated_at)
            + timedelta(seconds=self.settings.learning_review_seconds)
            if state.evaluated_at
            else None,
            "last_training_attempt": jobs[0]["created_at"] if jobs else None,
            "error": state.error,
            "checkpoints": checkpoints,
            "jobs": jobs,
            "job_totals": totals,
            "daily_history": daily,
            "champion_history": champion_history,
            "successful_promotions": promotions,
            "verified_forward_recommendations": recommendations,
            "models": models,
            "history": events,
            "shadow_observations": shadows,
            "champions": {league: self.registry.current(league) for league in ["NFL", "NBA"]},
            "providers": self.sports.store.status(),
            "automatic_promotion": False,
            "mode": "paper",
            "live_enabled": False,
            "profitability_supported": False,
            "policy": {
                "min_new_games": {
                    "NFL": self.settings.learning_min_new_games_nfl,
                    "NBA": self.settings.learning_min_new_games_nba,
                },
                "forward_min_games": self.settings.learning_forward_min_games,
                "forward_min_weeks": self.settings.learning_forward_min_weeks,
                "max_shadow_models_per_league": self.settings.learning_max_shadow_models,
                "training_timeout_seconds": self.settings.learning_training_timeout_seconds,
            },
            "note": "Research and shadow predictions cannot authorize execution. Pausing research preserves current safe checkpoints; champion approval is always manual.",
        }

    def analytics_counts(self):
        with self.sessions() as s:
            return {
                "successful_promotions": s.scalar(
                    select(func.count())
                    .select_from(LearningEvent)
                    .where(LearningEvent.action == "promotion_approved")
                ),
                "shadow_snapshots": s.scalar(select(func.count()).select_from(ShadowObservation)),
                "paired_model_games": sum(
                    (json.loads(r.evidence).get("forward_evaluation") or {}).get("games", 0)
                    for r in s.scalars(select(ModelEntry))
                ),
            }
