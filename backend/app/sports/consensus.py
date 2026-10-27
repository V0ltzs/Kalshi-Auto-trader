"""Informational licensed-book consensus; never a model input or trading override."""

from datetime import timedelta
from statistics import median

from ..domain import utcnow
from ..probability import devig


def sportsbook_consensus(game, quotes, now=None, minimum_books=3):
    now = now or utcnow()
    accepted = {}
    rejected = {"wrong_game": 0, "stale_or_future": 0, "unauthorized_source": 0}
    for quote in quotes:
        if quote.source != "the-odds-api":
            rejected["unauthorized_source"] += 1
            continue
        if (
            quote.league != game.league
            or quote.home_team != game.home_team
            or quote.away_team != game.away_team
            or abs((quote.starts_at - game.starts_at).total_seconds()) >= 60
        ):
            rejected["wrong_game"] += 1
            continue
        if any(not 0 <= (now - t).total_seconds() <= 300 for t in [quote.updated_at, quote.observed_at]):
            rejected["stale_or_future"] += 1
            continue
        # Do not count duplicate responses or regions as independent bookmakers.
        key = (quote.bookmaker, bool(quote.draw_decimal))
        prior = accepted.get(key)
        if prior is None or (quote.updated_at, quote.observed_at) > (prior.updated_at, prior.observed_at):
            accepted[key] = quote
    event_ids = {q.event_id for q in accepted.values()}
    if len(event_ids) > 1:
        return {
            "available": False,
            "reason": "Conflicting licensed event identifiers",
            "groups": [],
            "rejected": rejected,
        }
    groups = []
    for has_draw in [False, True]:
        rows = [q for q in accepted.values() if bool(q.draw_decimal) == has_draw]
        if not rows:
            continue
        probabilities = [
            devig([q.home_decimal, q.away_decimal] + ([q.draw_decimal] if has_draw else [])) for q in rows
        ]
        centers = [median(p[i] for p in probabilities) for i in range(3 if has_draw else 2)]
        centers = [p / sum(centers) for p in centers]
        groups.append(
            {
                "outcome_set": "home/away/draw" if has_draw else "home/away",
                "bookmakers": sorted(q.bookmaker for q in rows),
                "bookmaker_count": len(rows),
                "sufficient_books": len(rows) >= minimum_books,
                "home_probability": centers[0],
                "away_probability": centers[1],
                "draw_probability": centers[2] if has_draw else None,
                "home_probability_range": [
                    min(p[0] for p in probabilities),
                    max(p[0] for p in probabilities),
                ],
                "method": "Proportional no-vig per book, equal-book median, normalized outcome vector",
                "probability_semantics": "NFL two-way odds may refund ties; probabilities may be conditional on no tie"
                if game.league == "NFL" and not has_draw
                else "Outcome probabilities; provider settlement rules still require verification",
                "settlement_equivalence_verified": False,
            }
        )
    return {
        "available": any(g["sufficient_books"] for g in groups),
        "reason": None
        if any(g["sufficient_books"] for g in groups)
        else "Fewer than three fresh licensed bookmakers",
        "groups": groups,
        "rejected": rejected,
        "used_in_model_or_eligibility": False,
        "valid_until": min(
            (min(q.updated_at, q.observed_at) + timedelta(seconds=300) for q in accepted.values()),
            default=now,
        ),
    }
