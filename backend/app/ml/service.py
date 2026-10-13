import re
import threading
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from functools import wraps
from pathlib import Path

import numpy as np

from ..domain import Forecast, utcnow
from ..kalshi import DataUnavailable
from ..sports.types import NBA_ALIASES, NFL_ALIASES, team_code
from .features import FEATURES, state_at
from .models import load_model, train_models


def unavailable_forecast(reason):
    return Forecast(
        raw_probability=Decimal(".5"),
        conservative_probability=Decimal(0),
        no_conservative_probability=Decimal(0),
        uncertainty=Decimal(".5"),
        data_quality=0,
        model_version="independent-model-unavailable",
        basis="unavailable",
        factors=[reason, "No market-price probability fallback is used"],
    )


def synchronized(function):
    @wraps(function)
    def locked(self, *args, **kwargs):
        with self.lock:
            return function(self, *args, **kwargs)

    return locked


class ForecastService:
    def __init__(self, settings, store):
        self.lock = threading.RLock()
        self.settings, self.store = settings, store
        self.models = {}
        self.metadata = {}
        self.states = {}
        self.games = {}
        self.by_day = defaultdict(list)
        self.stats = {}
        self.injuries = {}
        self.reload()

    @synchronized
    def reload(self):
        self.models = {}
        self.metadata = {}
        self.states = {}
        self.games = {}
        self.by_day = defaultdict(list)
        self.stats = {}
        self.injuries = {}
        now = utcnow()
        for league in ("NFL", "NBA"):
            games = self.store.records("game", league)
            self.games[league] = games
            self.states[league] = state_at(games, league, now)
            for game in games:
                self.by_day[(league, game.game_date)].append(game)
            self.stats[league] = {
                s.team: s
                for s in sorted(
                    self.store.records("stats", league), key=lambda obj: (obj.season, obj.observed_at)
                )
            }
            self.injuries[league] = self.store.records("injury", league)
            try:
                model, meta = load_model(Path(self.settings.research_directory) / "models", league)
                self.models[league], self.metadata[league] = model, meta
            except (DataUnavailable, OSError):
                pass

    def train(self, league):
        games = self.store.records("game", league)
        meta = train_models(games, league, Path(self.settings.research_directory) / "models")
        self.reload()
        return meta

    @synchronized
    def match(self, market):
        parts = market.ticker.upper().split("-")
        if len(parts) < 3 or not re.fullmatch(r"KX(NFL|NBA)(GAME|SPREAD|TOTAL)", parts[0]):
            return None
        match = re.fullmatch(r"(\d{2})([A-Z]{3})(\d{2})([A-Z]{4,8})", parts[1])
        if not match:
            return None
        try:
            day = datetime.strptime("20" + match[1] + match[2] + match[3], "%Y%b%d").date()
        except ValueError:
            return None
        candidates = []
        aliases = NFL_ALIASES if market.league == "NFL" else NBA_ALIASES

        def variants(team):
            return {team, *[old for old, new in aliases.items() if new == team]}

        for game in self.by_day.get((market.league, day), []):
            pairs = {a + b for a in variants(game.away_team) for b in variants(game.home_team)}
            pairs |= {b + a for a in variants(game.away_team) for b in variants(game.home_team)}
            if match[4] in pairs:
                candidates.append(game)
        return candidates[0] if len(candidates) == 1 else None

    @synchronized
    def enrich(self, market):
        market.game_id, market.outcome_team, market.correlation_groups = None, None, []
        game = self.match(market)
        if game:
            week = game.game_date.isocalendar()
            market.game_id = game.game_id
            market.correlation_groups = [
                f"game:{game.game_id}",
                f"team:{game.league}:{game.home_team}:{week.year}-W{week.week}",
                f"team:{game.league}:{game.away_team}:{week.year}-W{week.week}",
            ]
            if market.ticker.split("-")[0] in {"KXNFLGAME", "KXNBAGAME"}:
                team = team_code(game.league, market.ticker.split("-")[-1])
                if team in {game.home_team, game.away_team}:
                    market.outcome_team = team
        return game

    @synchronized
    def forecast(self, market):
        game = self.enrich(market)
        if not game or not market.outcome_team:
            return unavailable_forecast(
                "No unambiguous scheduled game-winner mapping; spreads, totals and propositions require separate models"
            )
        return self.for_game(game, market.outcome_team)

    @synchronized
    def for_game(self, game, team):
        now = utcnow()
        league = game.league
        if game.starts_at <= now or game.status != "scheduled":
            return unavailable_forecast(
                "In-progress/final/canceled games are not supported by the pregame model"
            )
        if league not in self.models:
            return unavailable_forecast("No trained independent league model exists yet")
        model = self.models[league]
        meta = self.metadata[league]
        state = self.states[league]
        x = state.vector(game, team)
        components = model.components(x)[0]
        raw = float(model.raw(x)[0])
        p = float(model.predict(x)[0])
        low, high, n = model.interval(p)
        disagreement = float(np.std(components))
        low = max(0, min(p, low) - disagreement)
        high = min(1, max(p, high) + disagreement)
        warnings = []
        quality = 40 if meta["validated"] else 20
        last = [state.last_available.get(code) for code in (game.home_team, game.away_team)]
        if all(last) and all(0 <= (now - time).total_seconds() <= 180 * 86400 for time in last):
            quality += 20
        else:
            warnings.append("Team historical results are missing or older than 180 days")
        for code in (game.home_team, game.away_team):
            stats = self.stats[league].get(code)
            if (
                not stats
                or stats.games <= 0
                or len(stats.metrics) < 2
                or stats.season != game.season
                or not 0 <= (now - stats.observed_at).total_seconds() <= 86400
            ):
                warnings.append(f"{code}: current-season team statistics missing/stale")
        if not any("statistics" in w for w in warnings):
            quality += 20
        injured = []
        for code in (game.home_team, game.away_team):
            reports = [
                r
                for r in self.injuries[league]
                if r.team == code and 0 <= (now - r.observed_at).total_seconds() <= 21600
            ]
            if len(reports) < (40 if league == "NFL" else 12):
                warnings.append(f"{code}: fresh injury/roster coverage missing")
            injured.extend(r for r in reports if r.status.lower() not in {"healthy", "active", "probable"})
        if not any("coverage" in w for w in warnings):
            quality += 20
        if injured:
            warnings.append(
                "Unresolved injuries cannot be quantified by the current historical-results model"
            )
        if n < 30:
            warnings.append("Insufficient independent uncertainty-bin observations")
        last_test = datetime.fromisoformat(meta["walk_forward"][-1]["last_test_date"])
        if (now - last_test).total_seconds() > 365 * 86400:
            warnings.append("Model evaluation is older than one year")
        if not meta["validated"]:
            warnings.append("Held-out calibration/skill validation failed")
        contributions = model.logistic.coef_[0] * x
        ranked = sorted(
            zip(FEATURES, contributions, strict=True), key=lambda pair: abs(pair[1]), reverse=True
        )[:3]
        factors = [
            f"Independent Elo/logistic/boosted/Bayesian ensemble; outcome {team} wins",
            *[f"{name}: logistic log-odds contribution {value:+.3f}" for name, value in ranked],
            f"Uncertainty from separate historical bin: {n:g} effective games; 90% interval [{low:.3f}, {high:.3f}]",
            *warnings,
        ]
        return Forecast(
            raw_probability=Decimal(str(raw)),
            calibrated_probability=Decimal(str(p)),
            conservative_probability=Decimal(str(low)),
            no_conservative_probability=Decimal(str(1 - high)),
            uncertainty=Decimal(str(min(1, max(p - low, high - p)))),
            disagreement=Decimal(str(disagreement)),
            data_quality=min(100, quality),
            model_version=meta["model_version"],
            basis="independent-sports",
            validated=bool(meta["validated"]),
            provisional=bool(warnings),
            timestamp=now,
            factors=factors,
        )

    @synchronized
    def game_details(self, game):
        from ..probability import devig

        now = utcnow()
        quotes = [
            q
            for q in self.store.records("odds", game.league)
            if q.home_team == game.home_team
            and q.away_team == game.away_team
            and abs((q.starts_at - game.starts_at).total_seconds()) < 60
            and 0 <= (now - q.updated_at).total_seconds() <= 300
        ]
        return {
            "game": game,
            "team_statistics": [self.stats[game.league].get(t) for t in (game.home_team, game.away_team)],
            "injuries": [
                r
                for r in self.injuries[game.league]
                if r.team in (game.home_team, game.away_team) and r.status != "Healthy"
            ],
            "sportsbook_comparisons": [
                {
                    "quote": q,
                    "no_vig_probabilities": devig(
                        [q.home_decimal, q.away_decimal] + ([q.draw_decimal] if q.draw_decimal else [])
                    ),
                    "settlement_equivalence_verified": False,
                }
                for q in quotes
            ],
        }

    @synchronized
    def status(self):
        return {"models": self.metadata, "features": FEATURES, "price_inputs_used": False}
