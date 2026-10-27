"""Verify exchange payouts, append outcome evidence, and monitor independent predictions."""

import hashlib
import json
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from .database import ForecastOutcome
from .kalshi import DataUnavailable, settlement_value
from .research.history import market_detail


class SettlementService:
    def __init__(self, client, paper, forecasts, store):
        self.client, self.paper, self.forecasts, self.store = client, paper, forecasts, store

    async def reconcile(self):
        results = []
        for trade in self.paper.history():
            if trade["status"] != "open":
                continue
            row = await market_detail(self.client, trade["ticker"])
            if row.get("status") not in {"settled", "finalized"}:
                continue
            if row.get("event_ticker") != trade["event_ticker"]:
                raise DataUnavailable("Settlement event does not match original position")
            context = trade.get("selection")
            rules = row.get("rules_primary", "") + "\n" + row.get("rules_secondary", "")
            if context and hashlib.sha256(rules.encode()).hexdigest() != context["rules_sha256"]:
                raise DataUnavailable("Settlement rules changed; review required")
            value = settlement_value(row, trade["ticker"])
            evidence = self.forecasts.evidence.save("settlements", row, "Kalshi finalized dollar settlement")
            results.append(self.paper.settle_value(trade["request_id"], value, settlement_evidence=evidence))
        self.update_verified_scores()
        return results

    def update_verified_scores(self):
        now = self.paper.now()
        games = {g.game_id: g for league in ("NFL", "NBA") for g in self.store.records("game", league)}
        conflict = False
        with self.paper.transaction() as session:
            for record in session.scalars(select(ForecastOutcome)):
                row = json.loads(record.payload)
                if row.get("outcome") is not None or row.get("basis") != "independent-sports":
                    continue
                game = games.get(row.get("game_id"))
                if (
                    not game
                    or game.status != "final"
                    or game.observed_at > now
                    or game.result_available_at > now
                ):
                    continue
                forecast_time = datetime.fromisoformat(row["forecast_timestamp"].replace("Z", "+00:00"))
                if forecast_time >= game.starts_at:
                    continue
                value = Decimal(row["exchange_yes_value"])
                tied = game.home_score == game.away_score
                if value not in (0, 1) and not (game.league == "NFL" and tied and value == Decimal(".5")):
                    continue  # Fair-price cancellation is not a model win/loss.
                subject = row.get("outcome_team")
                if subject not in {game.home_team, game.away_team}:
                    continue
                subject_score, other_score = (
                    (game.home_score, game.away_score)
                    if subject == game.home_team
                    else (game.away_score, game.home_score)
                )
                expected_yes = (
                    Decimal(".5") if tied and game.league == "NFL" else int(subject_score > other_score)
                )
                if value != expected_yes:
                    row["score_verification"] = (
                        "Exchange payout conflicts with comparable final sports scores; review required"
                    )
                    record.payload, conflict = json.dumps(row), True
                    continue
                target = (
                    subject
                    if row["side"] == "yes"
                    else game.away_team
                    if subject == game.home_team
                    else game.home_team
                )
                score, other = (
                    (game.home_score, game.away_score)
                    if target == game.home_team
                    else (game.away_score, game.home_score)
                )
                row.update(
                    outcome=int(score > other),
                    target_team=target,
                    score_source=game.source,
                    score_verification="Verified final sports scores; strict win excludes ties",
                )
                record.payload = json.dumps(row)
        if conflict:
            self.paper.halt()
            raise DataUnavailable(
                "Exchange settlement conflicts with verified sports scores; paper halt active"
            )
