"""No execution authority: same-cutoff shadows and one prospective paired review."""

import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D

import numpy as np
from sqlalchemy import select

from ..database import ObservationSettlement, SportsRecord
from ..ml.evaluation import research_evaluation
from ..ml.validation import evaluate
from ..research.observation import assess
from ..sports.types import Game
from ..valuation import aware
from .registry import critical_code_sha256
from .schema import ModelEntry, ShadowObservation
from .storage import digest, event


def record_shadow(service, market, champion, paper):
    if champion.basis != "independent-sports" or not market.rules_verified:
        return
    with service.forecasts.lock:
        game = service.forecasts.match(market)
        current = service.registry.current(market.league)
        cutoff = champion.timestamp
        if (
            not game
            or not current
            or game.starts_at <= cutoff
            or current["version"] != champion.model_version
            or service.forecasts.loaded_at > cutoff
        ):
            return
        with service.sessions() as s:
            candidates = list(
                s.scalars(
                    select(ModelEntry)
                    .where(
                        ModelEntry.league == market.league, ModelEntry.status.in_(["shadow", "recommended"])
                    )
                    .order_by(ModelEntry.created_at, ModelEntry.version)
                )
            )
            selected = []
            for row in candidates:
                evidence = json.loads(row.evidence)
                if (
                    evidence.get("champion_version") == current["version"]
                    and evidence.get("champion_generation") == current["generation"]
                ):
                    selected.append(row)
                if len(selected) == service.settings.learning_max_shadow_models:
                    break
        snap = paper.portfolio()
        for entry in selected:
            if aware(entry.created_at) > cutoff:
                continue
            if entry.version not in service.shadow_cache:
                service.shadow_cache[entry.version] = service.registry.load(entry.version)
            model, meta = service.shadow_cache[entry.version]
            if datetime.fromisoformat(meta["labels_available_through"]) >= cutoff:
                continue
            shadow = service.forecasts.for_game(
                game, market.outcome_team, at=cutoff, model_override=(model, meta)
            )
            if shadow.timestamp != cutoff or shadow.calibrated_probability is None:
                continue
            key = digest(
                [
                    market.ticker,
                    market.observed_at.isoformat(),
                    current["version"],
                    current["generation"],
                    entry.version,
                ]
            )
            payload = {
                "schema_version": 1,
                "source": "Independent frozen models and read-only Kalshi book",
                "dataset_version": meta.get("dataset_version", meta.get("dataset_sha256")),
                "data_quality_status": "provisional" if shadow.provisional else "model_checks_passed",
                "champion": champion.model_dump(mode="json"),
                "challenger": shadow.model_dump(mode="json"),
                "champion_generation": current["generation"],
                "game_starts_at": game.starts_at.isoformat(),
                "target_team": market.outcome_team,
                "market": market.model_dump(mode="json"),
                "disagreement": str(abs(champion.calibrated_probability - shadow.calibrated_probability)),
                "hypothetical_sides": {
                    side: assess(market, shadow, side, paper, snap) for side in ["yes", "no"]
                },
                "execution_authority": False,
                "model_registered_at": aware(entry.created_at).isoformat(),
            }
            from fastapi.encoders import jsonable_encoder

            with service.registry.tx() as s:
                if not s.get(ShadowObservation, key):
                    s.add(
                        ShadowObservation(
                            key=key,
                            league=market.league,
                            game_id=game.game_id,
                            ticker=market.ticker,
                            observed_at=cutoff,
                            champion_version=current["version"],
                            challenger_version=entry.version,
                            payload=json.dumps(jsonable_encoder(payload, custom_encoder={D: str})),
                        )
                    )
        keep = {e.version for e in selected}
        for version in list(service.shadow_cache):
            if service.shadow_cache[version][1]["league"] == market.league and version not in keep:
                service.shadow_cache.pop(version)


def paired_results(sessions, entry, evidence, now):
    """Earliest pregame common target/game only; no favorable side selection."""
    with sessions() as s:
        rows = list(
            s.scalars(
                select(ShadowObservation)
                .where(
                    ShadowObservation.challenger_version == entry.version,
                    ShadowObservation.champion_version == evidence["champion_version"],
                )
                .order_by(ShadowObservation.observed_at, ShadowObservation.key)
            )
        )
        selected = {}
        excluded = defaultdict(int)
        for row in rows:
            raw = json.loads(row.payload)
            if row.game_id in selected:
                continue
            cutoff = aware(row.observed_at)
            if (
                raw["champion_generation"] != evidence.get("champion_generation")
                or cutoff < aware(entry.created_at)
                or cutoff > now
            ):
                continue
            game_row = s.get(SportsRecord, "game:" + row.game_id)
            settlement = s.get(ObservationSettlement, row.ticker)
            if (
                not game_row
                or not settlement
                or settlement.status != "verified"
                or aware(settlement.observed_at) > now
            ):
                continue
            game = Game.model_validate_json(game_row.payload)
            if (
                game.status != "final"
                or game.result_available_at > now
                or game.observed_at > now
                or cutoff >= game.starts_at
                or raw["game_starts_at"] != game.starts_at.isoformat()
            ):
                continue
            team = raw["target_team"]
            if team not in {game.home_team, game.away_team}:
                continue
            first, other = (
                (game.home_score, game.away_score)
                if team == game.home_team
                else (game.away_score, game.home_score)
            )
            expected = D(".5") if first == other and game.league == "NFL" else D(int(first > other))
            payout = D(json.loads(settlement.payload)["yes_value"])
            if payout not in [0, 1] and not (payout == D(".5") and first == other and game.league == "NFL"):
                excluded["fair_price_cancellation"] += 1
                continue
            if payout != expected:
                excluded["score_settlement_conflict"] += 1
                continue
            for key in ["champion", "challenger"]:
                if datetime.fromisoformat(raw[key]["timestamp"]) != cutoff:
                    break
            else:
                a, b = raw["challenger"]["calibrated_probability"], raw["champion"]["calibrated_probability"]
                if a is not None and b is not None:
                    selected[game.game_id] = {
                        "game_id": game.game_id,
                        "team": team,
                        "season": game.season,
                        "starts_at": game.starts_at,
                        "cutoff": cutoff,
                        "y": int(first > other),
                        "candidate": float(a),
                        "champion": float(b),
                    }
        return sorted(selected.values(), key=lambda r: (r["cutoff"], r["game_id"])), dict(excluded)


def forward_review(rows, minimum_games, minimum_weeks, experiment_index):
    """A single earliest eligible prefix; no repeated tuning on the review window."""
    used = []
    weeks = set()
    for row in rows:
        used.append(row)
        weeks.add(row["starts_at"].isocalendar()[:2])
        if len(used) >= minimum_games and len(weeks) >= minimum_weeks:
            break
    ready = len(used) >= minimum_games and len(weeks) >= minimum_weeks
    result = {
        "games": len(used),
        "week_clusters": len(weeks),
        "ready": ready,
        "frozen": ready,
        "improvement": False,
        "candidate_metrics": None,
        "champion_metrics": None,
        "paired_brier_interval": None,
        "alpha_budget": 0.05 / (experiment_index * (experiment_index + 1)),
        "experiment_index": experiment_index,
        "policy": "First predeclared eligible prefix only; family/experiment alpha spending, calendar-week bootstrap; no repeated test-set tuning",
        "limits": "Empirical bootstrap and repeated-team dependence are limitations, not an exact familywise guarantee",
    }
    if not ready:
        return result
    y = np.array([r["y"] for r in used])
    a = np.array([r["candidate"] for r in used])
    b = np.array([r["champion"] for r in used])
    if (
        not np.isfinite(a).all()
        or not np.isfinite(b).all()
        or not ((a > 0) & (a < 1) & (b > 0) & (b < 1)).all()
    ):
        return result | {"error": "Invalid forward probabilities"}
    ma, mb = evaluate(y, a, used), evaluate(y, b, used)
    grouped = defaultdict(list)
    for r, v in zip(used, (a - y) ** 2 - (b - y) ** 2, strict=True):
        grouped[r["starts_at"].isocalendar()[:2]].append(v)
    blocks = list(grouped.values())
    sizes = np.array([len(v) for v in blocks])
    sums = np.array([sum(v) for v in blocks])
    picks = np.random.default_rng(42).integers(0, len(blocks), (4000, len(blocks)))
    draws = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
    alpha = result["alpha_budget"]
    interval = np.quantile(draws, [alpha / 2, 1 - alpha / 2]).tolist()
    stable = True
    for season in {r["season"] for r in used}:
        idx = [i for i, r in enumerate(used) if r["season"] == season]
        if len(idx) >= 30 and np.mean((a[idx] - y[idx]) ** 2) > np.mean((b[idx] - y[idx]) ** 2) + 0.02:
            stable = False
    result.update(
        candidate_metrics=ma,
        champion_metrics=mb,
        paired_brier_interval=interval,
        no_critical_regression=stable,
        last_observation_cutoff=used[-1]["cutoff"].isoformat(),
        probability_ranges=research_evaluation(y, a, used)
        | {"selection": "Earliest common target per game, selected without labels"},
        improvement=bool(
            interval[1] < 0
            and ma["log_loss"] < mb["log_loss"]
            and ma["expected_calibration_error"] <= 0.08
            and ma["expected_calibration_error"] <= mb["expected_calibration_error"] + 0.01
            and stable
        ),
    )
    return result


def evaluate_ready(service):
    with service.sessions() as s:
        entries = list(
            s.scalars(
                select(ModelEntry)
                .where(ModelEntry.job_id.is_not(None))
                .order_by(ModelEntry.created_at, ModelEntry.version)
            )
        )
    for index, entry in enumerate(entries, 1):
        if entry.status not in ["shadow", "recommended"]:
            continue
        evidence = json.loads(entry.evidence)
        if evidence.get("forward_evaluation", {}) and evidence["forward_evaluation"].get("frozen"):
            continue
        current = service.registry.current(entry.league)
        if (
            not current
            or current["version"] != evidence["champion_version"]
            or current["generation"] != evidence["champion_generation"]
        ):
            continue
        pairs, excluded = paired_results(service.sessions, entry, evidence, service.now())
        review = forward_review(
            pairs,
            service.settings.learning_forward_min_games,
            service.settings.learning_forward_min_weeks,
            index,
        )
        meta = json.loads(entry.metadata_json)
        compatible = True
        try:
            service.registry.load(entry.version)
        except Exception:
            compatible = False
        checks = {
            "dataset_integrity": True,
            "no_leakage": not excluded.get("score_settlement_conflict")
            and bool(meta.get("chronology_checks_passed")),
            "reproducible": meta["reproducibility"]["passed"],
            "calibration": bool(meta["validated"]),
            "credible_forward_improvement": review["improvement"],
            "runtime_compatible": compatible,
            "paper_safety": meta["safety_checks"]["passed"]
            and meta["safety_checks"]["code_sha256"] == critical_code_sha256(),
            "no_critical_regression": review.get("no_critical_regression", False),
        }
        for ref in [meta["training_input"], meta["oos_predictions"]]:
            import hashlib

            try:
                checks["dataset_integrity"] &= (
                    hashlib.sha256((service.registry.directory / ref["file"]).read_bytes()).hexdigest()
                    == ref["sha256"]
                )
            except OSError:
                checks["dataset_integrity"] = False
        updated = {
            **evidence,
            "forward_evaluation": review,
            "excluded": excluded,
            "checks": checks,
            "recommended": all(checks.values()),
            "reason": "Eligible for authenticated manual approval"
            if all(checks.values())
            else "Forward evidence or verification insufficient",
        }
        with service.registry.tx() as s:
            row = s.get(ModelEntry, entry.version)
            if row.status not in ["shadow", "recommended"]:
                continue
            previous = json.loads(row.evidence).get("forward_evaluation")
            if previous and previous.get("frozen"):
                continue
            row.evidence = json.dumps(updated)
            if review["ready"]:
                row.status = "recommended" if updated["recommended"] else "rejected"
                event(
                    s,
                    service.now(),
                    "promotion_recommended" if updated["recommended"] else "challenger_rejected",
                    entry.league,
                    entry.version,
                    reason=updated["reason"],
                    forward_games=review["games"],
                )
