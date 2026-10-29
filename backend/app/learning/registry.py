"""Database-authoritative model pointers; activation requires explicit verified approval."""

import hashlib
import json
import re
from pathlib import Path

import numpy as np
from sqlalchemy import func, select

from ..domain import utcnow
from ..kalshi import DataUnavailable
from ..ml.models import load_model
from .schema import Champion, LearningState, ModelEntry
from .storage import LearningRejected, digest, event, immutable_file, transaction


def critical_code_sha256():
    root = Path(__file__).resolve().parents[1]
    files = sorted(root.rglob("*.py"))
    return hashlib.sha256(
        b"".join(str(p.relative_to(root)).encode() + p.read_bytes() for p in files)
    ).hexdigest()


def runtime_check(model, meta):
    x = np.zeros((2, len(meta["features"])))
    probabilities = model.predict(x)
    if not np.isfinite(probabilities).all() or not ((0 <= probabilities) & (probabilities <= 1)).all():
        raise DataUnavailable("Runtime probability compatibility failed")
    for p in probabilities:
        lo, hi, n = model.interval(float(p))
        if not 0 <= lo <= p <= hi <= 1 or n < 0:
            raise DataUnavailable("Runtime conservative interval compatibility failed")


class ModelRegistry:
    def __init__(self, engine, sessions, directory, enabled=True, clock=utcnow):
        self.engine, self.sessions, self.directory, self.now = engine, sessions, Path(directory), clock
        with self.tx() as s:
            if s.get(LearningState, 1) is None:
                s.add(LearningState(id=1, enabled=enabled))

    def tx(self):
        return transaction(self.engine, self.sessions)

    def bootstrap(self, versions):
        for league, meta in versions.items():
            with self.tx() as s:
                if s.get(Champion, league):
                    continue
                version = meta["model_version"]
                path = self.directory / (version + ".json")
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
                model, checked = load_model(self.directory, league, version=version, metadata_sha256=checksum)
                runtime_check(model, checked)
                if not s.get(ModelEntry, version):
                    s.add(
                        ModelEntry(
                            version=version,
                            league=league,
                            created_at=self.now(),
                            status="champion",
                            metadata_sha256=checksum,
                            metadata_json=json.dumps(checked),
                            evidence=json.dumps(
                                {"origin": "trusted-phase5-bootstrap", "automatic_promotion": False}
                            ),
                        )
                    )
                s.add(Champion(league=league, version=version, generation=1, changed_at=self.now()))
                event(s, self.now(), "champion_bootstrap", league, version, actor="verified-startup")

    def current(self, league):
        with self.sessions() as s:
            row = s.get(Champion, league)
            if not row:
                return None
            entry = s.get(ModelEntry, row.version)
            if entry is None:
                raise DataUnavailable("Champion registry reference is unavailable")
            return {
                "league": league,
                "version": row.version,
                "generation": row.generation,
                "metadata_sha256": entry.metadata_sha256,
            }

    def load(self, version):
        with self.sessions() as s:
            row = s.get(ModelEntry, version)
        if row is None:
            raise LearningRejected("Registered model does not exist")
        model, meta = load_model(
            self.directory, row.league, version=version, metadata_sha256=row.metadata_sha256
        )
        runtime_check(model, meta)
        return model, meta

    def register(self, league, job_id, directory, candidates, champion_version, *, token, result):
        """Verify files first; publish the whole cohort and job completion in one transaction."""
        from ..valuation import aware
        from .schema import LearningCheckpoint, LearningJob

        prepared = []
        for item in candidates:
            version = item["version"]
            model, meta = load_model(
                Path(directory), league, version=version, metadata_sha256=item["metadata_sha256"]
            )
            if meta.get("learning_job_id") != job_id:
                raise DataUnavailable("Challenger output does not match training job")
            runtime_check(model, meta)
            for ref in [meta["training_input"], meta["oos_predictions"]]:
                name = ref["file"]
                if (
                    Path(name).name != name
                    or hashlib.sha256((Path(directory) / name).read_bytes()).hexdigest() != ref["sha256"]
                ):
                    raise DataUnavailable("Frozen model data/prediction integrity failed")
            names = [
                version + ".joblib",
                version + ".json",
                meta["training_input"]["file"],
                meta["oos_predictions"]["file"],
            ]
            for name in names:
                if Path(name).name != name or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,240}", name):
                    raise DataUnavailable("Unsafe artifact member name")
                immutable_file(self.directory / name, (Path(directory) / name).read_bytes())
            prepared.append((item, meta))
        with self.tx() as s:
            job = s.get(LearningJob, job_id)
            worker = s.get(LearningState, 1)
            if (
                not job
                or job.status != "running"
                or job.token != token
                or aware(job.lease_until) <= self.now()
                or worker.owner != job.owner
                or not worker.lease_until
                or aware(worker.lease_until) <= self.now()
            ):
                raise LearningRejected("Stale training attempt cannot publish models")
            if not prepared or len(prepared) > 4:
                raise LearningRejected("A bounded completed candidate cohort is required")
            requested_code = json.loads(job.payload).get("code_sha256")
            if requested_code and (
                requested_code != critical_code_sha256()
                or any(meta["safety_checks"]["code_sha256"] != requested_code for _, meta in prepared)
            ):
                raise LearningRejected("Training code changed; stale cohort cannot publish")
            registered = []
            for item, meta in prepared:
                version = item["version"]
                if s.get(ModelEntry, version):
                    raise LearningRejected("Candidate version was already registered")
                viable = bool(
                    meta["validated"]
                    and meta["reproducibility"]["passed"]
                    and meta["safety_checks"]["passed"]
                )
                s.add(
                    ModelEntry(
                        version=version,
                        league=league,
                        job_id=job_id,
                        created_at=self.now(),
                        status="shadow" if viable else "rejected",
                        metadata_sha256=item["metadata_sha256"],
                        metadata_json=json.dumps(meta),
                        evidence=json.dumps(
                            {
                                "champion_version": champion_version,
                                "champion_generation": json.loads(job.payload).get("champion_generation"),
                                "recommended": False,
                                "forward_evaluation": None,
                                "reason": "Untouched paired forward evidence required"
                                if viable
                                else "Historical/runtime/reproducibility gate failed",
                            }
                        ),
                    )
                )
                event(
                    s,
                    self.now(),
                    "challenger_registered" if viable else "challenger_rejected",
                    league,
                    version,
                    job_id=job_id,
                    reason="Forward evidence required" if viable else "Historical gate failed",
                )
                registered.append(version)
            job.status, job.result, job.completed_at = (
                "completed",
                json.dumps({**result, "registered_models": registered}),
                self.now(),
            )
            job.owner, job.token, job.lease_until, job.error = None, None, None, None
            checkpoint = s.get(LearningCheckpoint, league)
            if checkpoint:
                ids = json.loads(job.payload).get("game_ids", [])
                checkpoint.trained_game_ids = json.dumps(ids)
                current_ids = json.loads(checkpoint.payload).get("current_game_ids", [])
                checkpoint.new_games = len(set(current_ids) - set(ids))
            event(s, self.now(), "training_completed", league, job_id=job_id, models=registered)
        return registered

    def decide(self, version, action, expected_version, expected_generation, actor, reason):
        if action not in {"approve", "reject", "rollback"} or not reason.strip():
            raise LearningRejected("A supported decision and explicit reason are required")
        with self.tx() as s:
            row = s.get(ModelEntry, version)
            if row is None:
                raise LearningRejected("Registered model does not exist")
            current = s.scalar(select(Champion).where(Champion.league == row.league).with_for_update())
            if (
                not current
                or current.version != expected_version
                or current.generation != expected_generation
            ):
                raise LearningRejected("Champion changed; refresh evidence before approving")
            if action == "reject":
                if current.version == version:
                    raise LearningRejected("Cannot reject the active champion")
                row.status = "rejected"
                event(s, self.now(), "challenger_rejected", row.league, version, actor=actor, reason=reason)
                return {"status": "rejected", "version": version}
            if current.version == version:
                raise LearningRejected("Model is already the champion")
            model, meta = load_model(
                self.directory, row.league, version=version, metadata_sha256=row.metadata_sha256
            )
            runtime_check(model, meta)
            if not meta.get("validated"):
                raise LearningRejected("Model validation is not acceptable")
            for ref in [meta.get("training_input"), meta.get("oos_predictions")]:
                if ref and (
                    Path(ref["file"]).name != ref["file"]
                    or hashlib.sha256((self.directory / ref["file"]).read_bytes()).hexdigest()
                    != ref["sha256"]
                ):
                    raise DataUnavailable("Promotion/rollback associated data integrity failed")
            evidence = json.loads(row.evidence)
            if action == "approve":
                forward_gate = getattr(self, "forward_gate", None)
                if forward_gate is not None and not forward_gate(version):
                    raise LearningRejected(
                        "Phase 7 primary and untouched final forward evidence is insufficient"
                    )
                if (
                    row.status != "recommended"
                    or not evidence.get("recommended")
                    or evidence.get("champion_version") != current.version
                    or evidence.get("champion_generation") != current.generation
                ):
                    raise LearningRejected(
                        "Verified untouched forward improvement is required before approval"
                    )
                checks = evidence.get("checks", {})
                required = {
                    "dataset_integrity",
                    "no_leakage",
                    "reproducible",
                    "calibration",
                    "credible_forward_improvement",
                    "runtime_compatible",
                    "paper_safety",
                    "no_critical_regression",
                }
                if not required.issubset(checks) or not all(checks[k] is True for k in required):
                    raise LearningRejected("Promotion verification is incomplete")
                if meta.get("safety_checks", {}).get("code_sha256") != critical_code_sha256():
                    raise LearningRejected("Safety evidence is stale after a code change")
            else:
                # Rollback is only to a previously active, verified champion.
                from .schema import LearningEvent

                known = s.scalar(
                    select(func.count())
                    .select_from(LearningEvent)
                    .where(
                        LearningEvent.version == version,
                        LearningEvent.action.in_(
                            ["champion_bootstrap", "promotion_approved", "rollback_approved"]
                        ),
                    )
                )
                if not known:
                    raise LearningRejected("Rollback target was never a verified champion")
            previous = current.version
            old = s.get(ModelEntry, previous)
            if old:
                old.status = "superseded"
            row.status = "champion"
            current.version, current.generation, current.changed_at = (
                version,
                current.generation + 1,
                self.now(),
            )
            event(
                s,
                self.now(),
                "promotion_approved" if action == "approve" else "rollback_approved",
                row.league,
                version,
                actor=actor,
                previous_version=previous,
                generation=current.generation,
                reason=reason,
                evidence_sha256=digest(evidence),
            )
            return {
                "status": "champion",
                "version": version,
                "generation": current.generation,
                "automatic": False,
            }
