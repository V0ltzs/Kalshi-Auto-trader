"""Immutable research-only decisions and honest 7/14/30-day coverage reporting."""

import hashlib
import json
from datetime import timedelta
from decimal import Decimal as D

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from ..database import (
    Audit,
    MarketObservation,
    ObservationSettlement,
    PerformancePoint,
    ResearchDecision,
    SportsRecord,
    WorkerHealth,
)
from ..finance import conservative_for, eligible, expected_value, position_size
from ..ml.evaluation import research_evaluation
from ..sports.types import Game
from ..valuation import aware


def rejection_category(reasons):
    if not reasons:
        return "qualified"
    text = reasons[0].lower()
    for word, category in [
        ("probability", "probability"),
        ("provisional", "model_validation"),
        ("quality", "data_quality"),
        ("stale", "stale_data"),
        ("roi", "net_roi"),
        ("liquidity", "liquidity"),
        ("spread", "liquidity"),
        ("fee", "fees"),
        ("halt", "risk_halt"),
        ("rules", "contract"),
        ("correlation", "exposure"),
    ]:
        if word in text:
            return category
    return "other"


def assess(market, forecast, side, paper, snapshot):
    p = conservative_for(forecast, side)
    central = forecast.calibrated_probability if side == "yes" else forecast.no_calibrated_probability
    price = market.yes_ask if side == "yes" else market.no_ask
    levels = market.yes_asks if side == "yes" else market.no_asks
    reasons = eligible(market, forecast, side, paper.now())
    if not market.rules_verified or not market.game_id or not market.outcome_team:
        reasons.append("Winner rules or canonical game mapping unverified")
    if forecast.basis != "independent-sports":
        reasons.append("Independent sports model unavailable")
    if snapshot["halted"]:
        reasons.append("Paper account halted")
    if not snapshot["marks_complete"] or not snapshot["correlation_complete"]:
        reasons.append("Portfolio marks/correlation incomplete")
    policy = snapshot["risk_policy"]
    ev = (
        expected_value(p, price, multiplier=market.fee_multiplier)
        if price is not None and 0 < price < 1
        else None
    )
    if p < policy["probability_threshold"]:
        reasons.append("Below configured conservative probability requirement")
    if ev and ev["expected_roi"] < policy["minimum_roi"]:
        reasons.append("Below configured minimum net ROI")
    quantity = (
        position_size(
            price,
            p,
            [paper.permitted_budget(snapshot, market)],
            levels[0].quantity if levels else 0,
            market.fee_multiplier,
        )
        if ev
        else 0
    )
    if not quantity:
        reasons.append("No permitted risk/liquidity quantity")
    reasons = list(dict.fromkeys(reasons))
    return {
        "model_probability": central,
        "conservative_probability": p,
        "price": price,
        "ev": ev,
        "liquidity": sum(level.quantity for level in levels),
        "recommended_quantity": quantity if not reasons else 0,
        "eligible_at_observation": not reasons,
        "reasons": reasons,
        "rejection_category": rejection_category(reasons),
        "observation_only": True,
        "automatic_probability_floor": "0.95",
        "automatic_roi_floor": "0.02",
    }


def record_decisions(paper, market, forecast, game=None, model_meta=None):
    snapshot = paper.portfolio()
    for side in ["yes", "no"]:
        key = hashlib.sha256(
            f"{market.ticker}:{side}:{market.observed_at.isoformat()}:{forecast.model_version}:{forecast.timestamp.isoformat()}".encode()
        ).hexdigest()
        row = assess(market, forecast, side, paper, snapshot)
        payload = {
            **row,
            "market": market,
            "forecast": forecast,
            "game_id": market.game_id,
            "outcome_team": market.outcome_team,
            "game_starts_at": game.starts_at if game else None,
            "game_home": game.home_team if game else None,
            "game_away": game.away_team if game else None,
            "model_trained_at": (model_meta or {}).get("trained_at"),
            "training_results_through": (model_meta or {}).get("labels_available_through"),
            "rules_sha256": hashlib.sha256(market.rules.encode()).hexdigest(),
        }
        with paper.sessions.begin() as session:
            if session.get(ResearchDecision, key):
                continue
            session.add(
                ResearchDecision(
                    key=key,
                    ticker=market.ticker,
                    side=side,
                    game_id=market.game_id,
                    target_team=market.outcome_team
                    if side == "yes" or not game
                    else game.away_team
                    if market.outcome_team == game.home_team
                    else game.home_team,
                    game_starts_at=game.starts_at if game else None,
                    league=market.league,
                    observed_at=max(market.observed_at, forecast.timestamp),
                    closes_at=market.close_time,
                    model_version=forecast.model_version,
                    model_probability=row["model_probability"],
                    conservative_probability=row["conservative_probability"],
                    expected_roi=row["ev"]["expected_roi"] if row["ev"] else None,
                    price=row["price"],
                    fee=row["ev"]["fees"] if row["ev"] else None,
                    liquidity=row["liquidity"],
                    eligible=row["eligible_at_observation"],
                    rejection_category=row["rejection_category"],
                    payload=json.dumps(jsonable_encoder(payload, custom_encoder={D: str})),
                )
            )


class ObservationService:
    def __init__(self, paper, forecasts, sports, workers=None):
        self.paper, self.forecasts, self.sports, self.workers = paper, forecasts, sports, workers

    def watchlist(
        self, minimum=0.85, league="ALL", sort="probability", search="", rejection="ALL", offset=0, limit=100
    ):
        if (
            minimum not in {0.85, 0.90, 0.95}
            or league not in {"ALL", "NFL", "NBA"}
            or sort not in {"probability", "conservative", "roi", "liquidity", "recent"}
        ):
            raise ValueError("Research filters are 85/90/95 percent, NFL/NBA/ALL and supported sort keys")
        if offset < 0 or not 1 <= limit <= 200:
            raise ValueError("Nonnegative offset and limit between 1 and 200 required")
        with self.paper.sessions() as session:
            latest = select(
                ResearchDecision.key.label("key"),
                func.row_number()
                .over(
                    partition_by=(ResearchDecision.ticker, ResearchDecision.side),
                    order_by=(ResearchDecision.observed_at.desc(), ResearchDecision.key),
                )
                .label("rank"),
            ).subquery()
            q = (
                select(ResearchDecision)
                .join(latest, latest.c.key == ResearchDecision.key)
                .where(latest.c.rank == 1, ResearchDecision.model_probability >= D(str(minimum)))
            )
            if league != "ALL":
                q = q.where(ResearchDecision.league == league)
            if search:
                q = q.where(ResearchDecision.ticker.ilike("%" + search + "%"))
            if rejection != "ALL":
                q = q.where(ResearchDecision.rejection_category == rejection)
            total = session.scalar(select(func.count()).select_from(q.subquery()))
            key = {
                "probability": ResearchDecision.model_probability,
                "conservative": ResearchDecision.conservative_probability,
                "roi": ResearchDecision.expected_roi,
                "liquidity": ResearchDecision.liquidity,
                "recent": ResearchDecision.observed_at,
            }[sort]
            rows = list(
                session.scalars(q.order_by(key.desc(), ResearchDecision.key).offset(offset).limit(limit))
            )
        return {
            "observation_only": True,
            "minimum_predicted_probability": minimum,
            "automatic_threshold_unchanged": ".95",
            "total": total,
            "items": [
                {
                    "key": r.key,
                    "observed_at": aware(r.observed_at),
                    "ticker": r.ticker,
                    "side": r.side,
                    "league": r.league,
                    "model_version": r.model_version,
                    "snapshot_age_seconds": max(0, (self.paper.now() - aware(r.observed_at)).total_seconds()),
                    "current_execution_eligible": False,
                    **json.loads(r.payload),
                }
                for r in rows
            ],
            "note": "Recorded observations, including rejected/stale forecasts. This watchlist never authorizes orders.",
        }

    def report(self, days=7):
        if days not in {7, 14, 30}:
            raise ValueError("7, 14 or 30 days required")
        now = self.paper.now()
        start = now - timedelta(days=days)
        with self.paper.sessions() as s:
            first = s.scalar(select(func.min(ResearchDecision.observed_at)))
            count = s.scalar(
                select(func.count())
                .select_from(ResearchDecision)
                .where(ResearchDecision.observed_at >= start)
            )
            selected = select(ResearchDecision).where(ResearchDecision.observed_at >= start)
            categories = [
                {"category": r[0], "decisions": r[1]}
                for r in s.execute(
                    select(ResearchDecision.rejection_category, func.count())
                    .where(ResearchDecision.observed_at >= start)
                    .group_by(ResearchDecision.rejection_category)
                )
            ]
            thresholds = {
                str(t): s.scalar(
                    select(func.count())
                    .select_from(ResearchDecision)
                    .where(
                        ResearchDecision.observed_at >= start, ResearchDecision.model_probability >= D(str(t))
                    )
                )
                for t in [0.85, 0.90, 0.95]
            }
            probability = s.scalar(
                select(func.count()).select_from(
                    selected.where(ResearchDecision.conservative_probability >= D(".95")).subquery()
                )
            )
            roi = s.scalar(
                select(func.count()).select_from(
                    selected.where(ResearchDecision.expected_roi >= D(".02")).subquery()
                )
            )
            qualified = s.scalar(
                select(func.count()).select_from(selected.where(ResearchDecision.eligible).subquery())
            )
            last = s.scalar(select(func.max(ResearchDecision.observed_at)))
            avg_roi = s.scalar(
                select(func.avg(ResearchDecision.expected_roi)).where(ResearchDecision.observed_at >= start)
            )
            avg_fees = s.scalar(
                select(func.avg(ResearchDecision.fee)).where(ResearchDecision.observed_at >= start)
            )
            settled = s.scalar(
                select(func.count())
                .select_from(ObservationSettlement)
                .where(ObservationSettlement.status == "verified")
            )
            failure_count = s.scalar(
                select(func.count()).select_from(WorkerHealth).where(WorkerHealth.failures > 0)
            )
            historical_failures = s.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.action == "worker_failure", Audit.timestamp >= start)
            )
            books = s.scalar(
                select(func.count())
                .select_from(MarketObservation)
                .where(MarketObservation.observed_at >= start)
            )
            equity = s.scalar(
                select(func.count()).select_from(PerformancePoint).where(PerformancePoint.timestamp >= start)
            )
            forward = self.forward_metrics(s, start, now)
        age = (now - aware(first)).total_seconds() / 86400 if first else 0
        return {
            "mode": "paper",
            "live_enabled": False,
            "observation_only": True,
            "window_days": days,
            "started_at": aware(first) if first else None,
            "elapsed_days": age,
            "window_elapsed": age >= days,
            "coverage_note": "Elapsed wall time does not prove continuous coverage; only recorded snapshots are evidence",
            "decisions": count,
            "books": books,
            "equity_observations": equity,
            "recorded_probability_counts": thresholds,
            "conservative_95_decisions": probability,
            "net_roi_2_percent_decisions": roi,
            "all_gates_decisions": qualified,
            "rejected_decisions": count - qualified,
            "rejection_categories": categories,
            "rejection_definition": "One primary category per side/snapshot; full reasons retained",
            "average_conservative_net_roi": D(str(avg_roi)) if avg_roi is not None else None,
            "average_one_contract_fee": D(str(avg_fees)) if avg_fees is not None else None,
            "last_prediction": aware(last) if last else None,
            "verified_market_settlements": settled,
            "current_worker_failures": failure_count,
            "recorded_worker_failures_in_window": historical_failures,
            "historical_net_profit": None,
            "historical_roi": None,
            "forward_model_evaluation": forward,
            "profitability_supported": False,
            "historical_profitability_status": "Unmeasurable without linked complete historical executable books, valid model decisions, fee and settlement coverage",
            "models": self.forecasts.status(),
            "providers": self.sports.store.status(),
            "research_threshold_note": "85/90/95 percent central-probability filters are observation only; 95% conservative / 2% net ROI trading gates are unchanged",
        }

    @staticmethod
    def forward_metrics(session, start, now):
        from datetime import datetime

        ranks = select(
            ResearchDecision.key.label("key"),
            func.row_number()
            .over(
                partition_by=(
                    ResearchDecision.game_id,
                    ResearchDecision.target_team,
                    ResearchDecision.model_version,
                ),
                order_by=(ResearchDecision.observed_at, ResearchDecision.key),
            )
            .label("rank"),
        )
        ranks = ranks.where(
            ResearchDecision.game_id.is_not(None),
            ResearchDecision.model_probability.is_not(None),
            ResearchDecision.observed_at >= start,
            ResearchDecision.observed_at < ResearchDecision.game_starts_at,
        ).subquery()
        rows = session.execute(
            select(ResearchDecision, ObservationSettlement)
            .join(ranks, ranks.c.key == ResearchDecision.key)
            .join(ObservationSettlement, ObservationSettlement.ticker == ResearchDecision.ticker)
            .where(ranks.c.rank == 1, ObservationSettlement.status == "verified")
        )
        grouped = {}
        conflicts = 0
        for decision, settlement in rows:
            raw = session.get(SportsRecord, "game:" + decision.game_id)
            if not raw:
                continue
            game = Game.model_validate_json(raw.payload)
            payload = json.loads(decision.payload)
            trained = payload.get("model_trained_at")
            if not trained or datetime.fromisoformat(trained.replace("Z", "+00:00")) > aware(
                decision.observed_at
            ):
                continue
            if (
                game.status != "final"
                or game.result_available_at > now
                or game.observed_at > now
                or aware(settlement.observed_at) > now
            ):
                continue
            value = D(json.loads(settlement.payload)["yes_value"])
            subject = payload.get("outcome_team")
            if subject not in {game.home_team, game.away_team}:
                continue
            a, b = (
                (game.home_score, game.away_score)
                if subject == game.home_team
                else (game.away_score, game.home_score)
            )
            expected = D(".5") if a == b and game.league == "NFL" else D(int(a > b))
            if value not in [0, 1] and not (value == D(".5") and a == b and game.league == "NFL"):
                continue
            if value != expected:
                conflicts += 1
                continue
            outcome = (
                int(game.home_score > game.away_score)
                if decision.target_team == game.home_team
                else int(game.away_score > game.home_score)
            )
            grouped.setdefault(decision.model_version, []).append(
                {
                    "game_id": game.game_id,
                    "team": decision.target_team,
                    "season": game.season,
                    "starts_at": game.starts_at,
                    "probability": float(decision.model_probability),
                    "outcome": outcome,
                }
            )
        return {
            "score_conflicts_excluded": conflicts,
            "models": [
                {
                    "model_version": version,
                    "predictions": len(rows),
                    "brier": sum((r["probability"] - r["outcome"]) ** 2 for r in rows) / len(rows),
                    "probability_ranges": research_evaluation(
                        [r["outcome"] for r in rows], [r["probability"] for r in rows], rows
                    )
                    | {"availability": "Recorded forward observations, not imputed retrospective forecasts"},
                }
                for version, rows in grouped.items()
            ],
            "note": "Earliest recorded pregame target/model forecast only, verified exchange payout and comparable final sports scores; no hindsight rewriting",
        }
