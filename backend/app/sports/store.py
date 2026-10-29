"""Durable normalized data. Failures never overwrite last-known-good feed rows."""

import json

from sqlalchemy import select

from ..database import FeedRun, SportsRecord
from ..domain import utcnow
from .types import Game, InjuryReport, OddsQuote, TeamStatistics

MODELS = {"game": Game, "injury": InjuryReport, "stats": TeamStatistics, "odds": OddsQuote}


class SportsStore:
    def __init__(self, sessions):
        self.sessions = sessions

    def save(self, kind, records, source, metadata=None):
        from ..learning.data import record_observation

        records = list(records)
        with self.sessions.begin() as session:
            for obj in records:
                record_observation(session, kind, obj, source)
                if kind == "game":
                    key = f"game:{obj.game_id}"
                elif kind == "stats":
                    key = f"stats:{obj.league}:{obj.season}:{obj.team}"
                elif kind == "injury":
                    key = f"injury:{obj.league}:{obj.player_id}"
                else:
                    key = f"odds:{obj.league}:{obj.event_id}:{obj.bookmaker}"
                old = session.get(SportsRecord, key)
                if old:
                    prior = MODELS[kind].model_validate_json(old.payload)
                    if prior.observed_at > obj.observed_at:
                        continue
                    old.payload, old.observed_at = obj.model_dump_json(), obj.observed_at
                else:
                    session.add(
                        SportsRecord(
                            key=key,
                            kind=kind,
                            league=obj.league,
                            observed_at=obj.observed_at,
                            payload=obj.model_dump_json(),
                        )
                    )
            session.add(
                FeedRun(
                    source=source,
                    observed_at=utcnow(),
                    metadata_json=json.dumps(
                        {"status": "ok", "kind": kind, "rows": len(records), **(metadata or {})}
                    ),
                )
            )

    def failure(self, source, message, metadata=None):
        with self.sessions.begin() as session:
            session.add(
                FeedRun(
                    source=source,
                    observed_at=utcnow(),
                    metadata_json=json.dumps({"status": "unavailable", "error": message, **(metadata or {})}),
                )
            )

    def records(self, kind, league):
        with self.sessions() as session:
            rows = session.scalars(
                select(SportsRecord).where(SportsRecord.kind == kind, SportsRecord.league == league)
            )
            return [MODELS[kind].model_validate_json(row.payload) for row in rows]

    def status(self):
        from sqlalchemy import func

        with self.sessions() as session:
            counts = session.execute(
                select(SportsRecord.league, SportsRecord.kind, func.count()).group_by(
                    SportsRecord.league, SportsRecord.kind
                )
            ).all()
            latest = list(session.scalars(select(FeedRun).order_by(FeedRun.id.desc()).limit(20)))
            return {
                "counts": [{"league": league, "kind": k, "rows": n} for league, k, n in counts],
                "feeds": [
                    {"source": r.source, "observed_at": r.observed_at, **json.loads(r.metadata_json)}
                    for r in latest
                ],
            }
