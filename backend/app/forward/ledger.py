"""Actual first-receipt pregame predictions; corrections/results append separate events."""

import hashlib
import json
import math
import time
from datetime import datetime
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import exists, func, select

from ..database import ObservationSettlement, SportsRecord
from ..domain import utcnow
from ..learning.schema import DataObservation, ModelEntry, ShadowObservation
from ..learning.storage import LearningRejected, digest
from ..ml.features import ADVANCED_VERSION
from ..sports.types import Game
from ..valuation import aware
from .schema import ForwardEvent, ForwardPrediction


def json_text(value):
    return json.dumps(jsonable_encoder(value, custom_encoder={Decimal: str}), sort_keys=True)


class ForwardLedger:
    def __init__(self, learning, forecasts, clock=utcnow):
        self.learning, self.forecasts, self.now = learning, forecasts, clock
        self.sessions = learning.sessions
        self.data_versions = {}
        self.last_capture_ms = None
        self.resolve_cursor = 0

    def capture(self, market, champion):
        started = time.perf_counter()
        with self.forecasts.lock:
            game = self.forecasts.match(market)
            current = self.learning.registry.current(market.league)
            now, cutoff = self.now(), champion.timestamp
            if (
                not game
                or not current
                or not market.rules_verified
                or champion.basis != "independent-sports"
                or champion.calibrated_probability is None
                or game.status != "scheduled"
                or not cutoff < game.starts_at
                or not 0 <= (now - cutoff).total_seconds() <= 15
                or self.forecasts.loaded_at > cutoff
                or current["version"] != champion.model_version
                or self.forecasts.generations.get(market.league) != current["generation"]
            ):
                return []
            items = [("champion", champion.model_dump(mode="json"), self.forecasts.metadata[market.league])]
            with self.sessions() as s:
                shadows = list(
                    s.scalars(
                        select(ShadowObservation).where(
                            ShadowObservation.ticker == market.ticker,
                            ShadowObservation.observed_at == cutoff,
                            ShadowObservation.champion_version == champion.model_version,
                        )
                    )
                )
                for row in shadows:
                    meta_row = s.get(ModelEntry, row.challenger_version)
                    raw = json.loads(row.payload)
                    if (
                        meta_row
                        and aware(meta_row.created_at) <= cutoff
                        and raw["champion_generation"] == current["generation"]
                    ):
                        items.append(("challenger", raw["challenger"], json.loads(meta_row.metadata_json)))
            cache_key = (market.league, self.forecasts.loaded_at)
            if cache_key not in self.data_versions:
                self.data_versions = {
                    cache_key: digest(
                        [g.model_dump(mode="json") for g in self.forecasts.games[market.league]]
                    )
                }
            result = []
            cohort = digest(sorted(f["model_version"] for _, f, _ in items))
            for role, forecast, meta in items:
                p = forecast["calibrated_probability"]
                issued = datetime.fromisoformat(forecast["timestamp"])
                labels = datetime.fromisoformat(meta["labels_available_through"])
                if (
                    issued != cutoff
                    or labels >= cutoff
                    or not math.isfinite(float(p))
                    or not 0 < float(p) < 1
                ):
                    continue
                state = self.forecasts.states[market.league]
                vector = (
                    state.advanced_vector if meta.get("feature_version") == ADVANCED_VERSION else state.vector
                )
                x = vector(game, market.outcome_team)
                synthetic = (
                    "synthetic" in game.source.lower() or "synthetic" in forecast["model_version"].lower()
                )
                payload = {
                    "schema_version": 1,
                    "provenance": "synthetic-test-fixture" if synthetic else "genuine-pregame-first-receipt",
                    "event_start": game.starts_at,
                    "game_id": game.game_id,
                    "league": game.league,
                    "target_team": market.outcome_team,
                    "home_team": game.home_team,
                    "away_team": game.away_team,
                    "season": game.season,
                    "model_version": forecast["model_version"],
                    "model_artifact_sha256": meta["artifact_sha256"],
                    "feature_version": meta["feature_version"],
                    "features": meta.get("features", []),
                    "feature_values": x.tolist(),
                    "configuration_sha256": meta.get("configuration_sha256"),
                    "data_version": self.data_versions[cache_key],
                    "data_loaded_at": self.forecasts.loaded_at,
                    "data_availability_cutoff": cutoff,
                    "training_labels_available_through": labels,
                    "model_registered_before_prediction": True,
                    "prediction": forecast,
                    "champion_version": current["version"],
                    "champion_generation": current["generation"],
                    "market": market.model_dump(mode="json"),
                    "market_probability": market.yes_ask,
                    "market_probability_basis": "Executable YES ask, not a fair-probability label",
                    "data_quality_status": "provisional"
                    if forecast["provisional"]
                    else "model_checks_passed",
                    "source": game.source,
                    "schedule_retrieved_at": game.observed_at,
                    "execution_authority": False,
                }
                # The earliest common cohort is selected without outcomes. Repeated
                # quotes stay in the existing archive, not independent ledger samples.
                key = digest(
                    [
                        game.game_id,
                        market.outcome_team,
                        forecast["model_version"],
                        current["generation"],
                        cohort,
                    ]
                )
                with self.learning.registry.tx() as s:
                    if not s.get(ForwardPrediction, key):
                        s.add(
                            ForwardPrediction(
                                key=key,
                                league=game.league,
                                event_id=game.game_id,
                                ticker=market.ticker,
                                target_team=market.outcome_team,
                                model_version=forecast["model_version"],
                                role=role,
                                issued_at=issued,
                                starts_at=game.starts_at,
                                data_cutoff=cutoff,
                                validity="synthetic_fixture" if synthetic else "pregame_model_prediction",
                                payload_sha256=digest(json.loads(json_text(payload))),
                                payload=json_text(payload),
                            )
                        )
                result.append(key)
            self.last_capture_ms = (time.perf_counter() - started) * 1000
            return result

    def append_event(self, prediction_id, kind, payload):
        key = digest([prediction_id, kind, payload])
        with self.learning.registry.tx() as s:
            if not s.get(ForwardPrediction, prediction_id):
                raise LearningRejected("Prediction not found")
            if not s.get(ForwardEvent, key):
                s.add(
                    ForwardEvent(
                        key=key,
                        prediction_id=prediction_id,
                        at=self.now(),
                        kind=kind,
                        payload=json_text(payload),
                    )
                )
        return key

    def invalidate(self, prediction_id, reason, actor):
        return self.append_event(prediction_id, "invalidated", {"reason": reason, "actor": actor})

    def resolve(self, limit=200):
        now = self.now()
        with self.sessions() as s:
            # Rotate a bounded audit, including prior results, to detect later score revisions.
            query = (
                select(ForwardPrediction)
                .where(ForwardPrediction.starts_at < now)
                .order_by(ForwardPrediction.starts_at, ForwardPrediction.key)
            )
            rows = list(s.scalars(query.offset(self.resolve_cursor).limit(limit)))
            if not rows and self.resolve_cursor:
                self.resolve_cursor = 0
                rows = list(s.scalars(query.limit(limit)))
            self.resolve_cursor += len(rows)
            pending = []
            for row in rows:
                raw = json.loads(row.payload)
                stored = s.get(SportsRecord, "game:" + row.event_id)
                settled = s.get(ObservationSettlement, row.ticker)
                if not stored or not settled or aware(settled.observed_at) > now:
                    continue
                try:
                    game = Game.model_validate_json(stored.payload)
                except ValueError:
                    pending.append(
                        (
                            row.key,
                            "conflict",
                            {
                                "game_id": row.event_id,
                                "outcome": None,
                                "reason": "Final record schema invalid; no result assumed",
                            },
                        )
                    )
                    continue
                if (
                    game.status != "final"
                    or game.observed_at > now
                    or game.result_available_at > now
                    or game.home_score is None
                    or game.away_score is None
                ):
                    continue
                revisions = [
                    Game.model_validate(json.loads(r.payload)["data"])
                    for r in s.scalars(
                        select(DataObservation).where(
                            DataObservation.event_id == row.event_id,
                            DataObservation.kind == "game",
                            DataObservation.available_at <= now,
                            DataObservation.retrieved_at <= now,
                            DataObservation.quality == "observed",
                        )
                    )
                ]
                scores = {(g.home_score, g.away_score) for g in revisions if g.status == "final"}
                details = json.loads(settled.payload)
                market = raw["market"]
                expected_rules = hashlib.sha256(market["rules"].encode()).hexdigest()
                conflict = (
                    settled.status != "verified"
                    or len(scores) > 1
                    or game.starts_at != aware(row.starts_at)
                    or aware(row.issued_at) >= game.starts_at
                    or game.home_team != raw["home_team"]
                    or game.away_team != raw["away_team"]
                    or row.target_team not in {game.home_team, game.away_team}
                    or details.get("event_ticker") != market["event_ticker"]
                    or details.get("rules_sha256") != expected_rules
                    or digest(raw) != row.payload_sha256
                )
                won = (
                    game.home_score > game.away_score
                    if row.target_team == game.home_team
                    else game.away_score > game.home_score
                )
                tied = game.home_score == game.away_score
                expected = Decimal(".5") if tied and game.league == "NFL" else Decimal(int(won))
                value = details.get("yes_value")
                conflict = conflict or value is None or Decimal(value) != expected
                payload = {
                    "game_id": game.game_id,
                    "source": game.source,
                    "source_observed_at": game.observed_at.isoformat(),
                    "result_available_at": game.result_available_at.isoformat(),
                    "home_score": game.home_score,
                    "away_score": game.away_score,
                    "outcome": None if conflict else int(won),
                    "strict_win_excludes_ties": True,
                    "settlement": details,
                    "reason": "Identity, score, rules or settlement conflict"
                    if conflict
                    else "Verified comparable final sports result and exchange payout",
                }
                # Receipt changes alone do not create another resolution or settlement.
                payload.pop("source_observed_at")
                pending.append((row.key, "conflict" if conflict else "resolved", payload))
        for key, kind, payload in pending:
            self.append_event(key, kind, payload)
        return len(pending)

    def records(self, limit=200):
        with self.sessions() as s:
            return [
                {"id": r.key, "role": r.role, "validity": r.validity, **json.loads(r.payload)}
                for r in s.scalars(
                    select(ForwardPrediction).order_by(ForwardPrediction.issued_at.desc()).limit(limit)
                )
            ]

    def counts(self):
        with self.sessions() as s:
            total = s.scalar(select(func.count()).select_from(ForwardPrediction))
            latest = s.scalar(
                select(func.max(ForwardPrediction.issued_at)).where(
                    ForwardPrediction.validity == "pregame_model_prediction",
                    ~exists().where(
                        ForwardEvent.prediction_id == ForwardPrediction.key,
                        ForwardEvent.kind.in_(["conflict", "invalidated"]),
                    ),
                )
            )
            resolved_query = select(ForwardPrediction).where(
                exists().where(
                    ForwardEvent.prediction_id == ForwardPrediction.key, ForwardEvent.kind == "resolved"
                ),
                ~exists().where(
                    ForwardEvent.prediction_id == ForwardPrediction.key,
                    ForwardEvent.kind.in_(["conflict", "invalidated"]),
                ),
            )
            resolved = s.scalar(select(func.count()).select_from(resolved_query.subquery()))
            genuine = s.scalar(
                select(func.count())
                .select_from(ForwardPrediction)
                .where(ForwardPrediction.validity == "pregame_model_prediction")
            )
            genuine_resolved = s.scalar(
                select(func.count()).select_from(
                    resolved_query.where(ForwardPrediction.validity == "pregame_model_prediction").subquery()
                )
            )
            games = s.scalar(select(func.count(func.distinct(ForwardPrediction.event_id))))
            last_resolution = s.scalar(
                select(func.max(ForwardEvent.at)).where(ForwardEvent.kind == "resolved")
            )
            return {
                "predictions": total,
                "genuine_predictions": genuine,
                "genuine_resolved_predictions": genuine_resolved,
                "unique_games": games,
                "resolved_predictions": resolved,
                "unresolved_predictions": total - resolved,
                "latest_valid_prediction": aware(latest) if latest else None,
                "last_resolved_game_at": aware(last_resolution) if last_resolution else None,
            }
