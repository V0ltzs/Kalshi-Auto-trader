"""First-seen immutable sports revisions; no backdating of historical receipt."""

import hashlib
import json
from collections import defaultdict

from sqlalchemy import select

from ..domain import utcnow
from ..sports.types import Game, canonical_game_id
from ..valuation import aware
from .schema import DataObservation
from .storage import digest, immutable_file

SCHEMA = "normalized-sports-observation-v1"


def record_observation(session, kind, obj, source, retrieved_at=None):
    now = retrieved_at or utcnow()
    raw = obj.model_dump(mode="json")
    semantic = {k: v for k, v in raw.items() if k != "observed_at"}
    version = digest({"schema": SCHEMA, "kind": kind, "data": semantic})
    identity = (
        getattr(obj, "game_id", None)
        or getattr(obj, "event_id", None)
        or f"{obj.league}:{getattr(obj, 'team', '')}:{getattr(obj, 'player_id', '')}:{getattr(obj, 'season', '')}"
    )
    key = digest([kind, source, identity, version])
    if session.get(DataObservation, key):
        return False
    quality = "observed"
    if obj.observed_at > now:
        quality = "future_source_timestamp"
    if isinstance(obj, Game) and obj.game_id != canonical_game_id(
        obj.league, obj.game_date, obj.away_team, obj.home_team
    ):
        quality = "invalid_identity"
    available = (
        max(now, obj.result_available_at) if isinstance(obj, Game) and obj.result_available_at else now
    )
    session.add(
        DataObservation(
            key=key,
            kind=kind,
            league=obj.league,
            event_id=identity,
            source=source,
            retrieved_at=now,
            event_at=getattr(obj, "starts_at", None),
            available_at=available,
            source_available_at=getattr(obj, "result_available_at", None),
            data_version=version,
            quality=quality,
            payload=json.dumps(
                {
                    "schema": SCHEMA,
                    "source": source,
                    "data": raw,
                    "availability_basis": "First observed by this journal; source result-release time may be imputed, not verified historical receipt",
                },
                sort_keys=True,
            ),
        )
    )
    return True


def snapshot(sessions, league, cutoff):
    grouped = defaultdict(list)
    gaps = defaultdict(int)
    with sessions() as s:
        rows = list(
            s.scalars(
                select(DataObservation).where(
                    DataObservation.kind == "game",
                    DataObservation.league == league,
                    DataObservation.available_at <= cutoff,
                )
            )
        )
    for r in rows:
        if r.quality != "observed":
            gaps[r.quality] += 1
            continue
        game = Game.model_validate(json.loads(r.payload)["data"])
        grouped[game.game_id].append((game, r))
    selected = []
    provenance = []
    for variants in grouped.values():
        finals = [(g, r) for g, r in variants if g.status == "final"]
        if not finals:
            continue
        scores = {(g.home_score, g.away_score) for g, _ in finals}
        if len(scores) != 1:
            gaps["conflicting_final_scores"] += 1
            continue
        game, row = max(variants, key=lambda pair: (aware(pair[1].retrieved_at), pair[1].key))
        if game.status != "final" or game.result_available_at > cutoff or game.starts_at >= cutoff:
            gaps["incomplete_or_future_final"] += 1
            continue
        selected.append(game)
        provenance.append(
            {
                "game_id": game.game_id,
                "observation_key": row.key,
                "data_version": row.data_version,
                "retrieved_at": aware(row.retrieved_at).isoformat(),
                "available_at": aware(row.available_at).isoformat(),
            }
        )
    selected.sort(key=lambda g: g.game_id)
    # Ignore retrieval-only changes; a result revision changes the dataset identity.
    version = digest(
        [{k: v for k, v in g.model_dump(mode="json").items() if k != "observed_at"} for g in selected]
    )
    return selected, {
        "dataset_version": version,
        "league": league,
        "cutoff": cutoff.isoformat(),
        "games": len(selected),
        "gaps": dict(gaps),
        "observations": sorted(provenance, key=lambda p: p["game_id"]),
        "historical_features": "Past-only results with conservative imputed release times; first-seen journal time is NOT backdated",
    }


def freeze(directory, games, provenance):
    content = "".join(g.model_dump_json() + "\n" for g in games).encode()
    sha = hashlib.sha256(content).hexdigest()
    path = directory / (sha + ".games.jsonl")
    immutable_file(path, content)
    immutable_file(
        directory / (sha + "." + digest(provenance)[:16] + ".provenance.json"),
        json.dumps(provenance, sort_keys=True).encode(),
    )
    return path, sha
