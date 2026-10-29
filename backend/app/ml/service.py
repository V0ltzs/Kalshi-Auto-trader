import re
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path

import numpy as np

from ..domain import Forecast, utcnow
from ..kalshi import DataUnavailable
from ..research.archive import EvidenceArchive
from ..sports.consensus import sportsbook_consensus
from ..sports.providers import NBA_NAMES, NFL_NAMES
from ..sports.types import NBA_ALIASES, NFL_ALIASES, team_code
from .features import ADVANCED_FEATURES, ADVANCED_VERSION, FEATURES, state_at
from .models import load_model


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


def winner_rules_verified(market, game):
    if market.market_type != "binary" or market.notional_value != 1 or not market.outcome_team:
        return False
    names = NFL_NAMES if game.league == "NFL" else NBA_NAMES
    if game.home_team not in names or game.away_team not in names:
        return False
    overrides = {
        "NFL": {"LAR": "Los Angeles R", "LAC": "Los Angeles C", "NYG": "New York G", "NYJ": "New York J"},
        "NBA": {"LAL": "Los Angeles L", "LAC": "Los Angeles C", "POR": "Portland"},
    }

    def forms(team):
        full = names[team]
        city = overrides[game.league].get(team, full.rsplit(" ", 1)[0])
        aliases = NFL_ALIASES if game.league == "NFL" else NBA_ALIASES
        codes = {team, *[old for old, new in aliases.items() if new == team]}
        if team in {"LAC", "LAR", "LAL"}:
            codes.add("LA")
        return {full, city, *[code + " " + full.split()[-1] for code in codes]}

    subject = market.yes_sub_title
    primary = market.rules.split("\n", 1)[0]
    rule = re.fullmatch(
        r"If (.+?) wins the (.+?) vs (.+?) (?:Pro|professional) (Football|Basketball) game originally scheduled for (.+?), then the market resolves to Yes\.",
        primary,
    )
    if not rule or subject != rule[1] or subject not in forms(market.outcome_team):
        return False
    if rule[4] != ("Football" if game.league == "NFL" else "Basketball"):
        return False
    if not (
        (rule[2] in forms(game.home_team) and rule[3] in forms(game.away_team))
        or (rule[3] in forms(game.home_team) and rule[2] in forms(game.away_team))
    ):
        return False
    try:
        return datetime.strptime(rule[5], "%b %d, %Y").date() == game.game_date
    except ValueError:
        return False


def synchronized(function):
    @wraps(function)
    def locked(self, *args, **kwargs):
        with self.lock:
            started = time.perf_counter()
            try:
                return function(self, *args, **kwargs)
            finally:
                if function.__name__ == "for_game":
                    self.last_prediction_ms = (time.perf_counter() - started) * 1000

    return locked


class ForecastService:
    def __init__(self, settings, store):
        self.lock = threading.RLock()
        self.settings, self.store = settings, store
        self.registry = None
        self.evidence = EvidenceArchive(settings.research_directory)
        self.models = {}
        self.metadata = {}
        self.generations = {}
        self.states = {}
        self.games = {}
        self.by_day = defaultdict(list)
        self.stats = {}
        self.injuries = {}
        self.last_prediction_ms = None
        self.reload()

    @synchronized
    def reload(self):
        self.models = {}
        self.metadata = {}
        self.generations = {}
        self.states = {}
        self.games = {}
        self.by_day = defaultdict(list)
        self.stats = {}
        self.injuries = {}
        now = utcnow()
        for league in ("NFL", "NBA"):
            games = [g for g in self.store.records("game", league) if g.observed_at <= now]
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
                current = self.registry.current(league) if self.registry else None
                if self.registry and current is None:
                    continue
                model, meta = load_model(
                    Path(self.settings.research_directory) / "models",
                    league,
                    **(
                        {"version": current["version"], "metadata_sha256": current["metadata_sha256"]}
                        if current
                        else {}
                    ),
                )
                self.models[league], self.metadata[league] = model, meta
                if current:
                    self.generations[league] = current["generation"]
            except (DataUnavailable, OSError):
                pass
        self.loaded_at = utcnow()

    def train(self, league):
        if self.registry is not None:
            return self.training_request(league)
        from .validation import train_validated

        games = self.store.records("game", league)
        meta = train_validated(games, league, Path(self.settings.research_directory) / "models")
        self.reload()
        return meta

    @synchronized
    def match(self, market):
        parts = market.ticker.upper().split("-")
        if len(parts) < 3 or not re.fullmatch(r"KX(NFL|NBA)(GAME|SPREAD|TOTAL)", parts[0]):
            return None
        if not parts[0].startswith("KX" + market.league) or market.event_ticker.upper() != "-".join(
            parts[:2]
        ):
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
        if not winner_rules_verified(market, game):
            return unavailable_forecast(
                "Winner contract rules, subject, or one-dollar binary payout are unverified"
            )
        market.rules_verified = True
        forecast = self.for_game(game, market.outcome_team)
        if market.quote_source == "kalshi-public-rest" and market.fee_verified:
            book = self.evidence.save(
                "books",
                market.model_dump(mode="json"),
                "Kalshi current public REST orderbook + market/event/series metadata",
                market.observed_at,
            )
            meta = self.metadata.get(game.league, {})
            through = meta.get("training_results_through")
            # Date-only coverage is rounded to the end of that UTC date;
            # strict replay must not pretend a more precise cutoff was recorded.
            through = (
                (datetime.fromisoformat(through).replace(tzinfo=UTC) + timedelta(days=1)).isoformat()
                if through
                else None
            )
            self.evidence.save(
                "decisions",
                {
                    "ticker": market.ticker,
                    "forecast": forecast.model_dump(mode="json"),
                    "book_sha256": book["sha256"],
                    "model_trained_at": meta.get("trained_at"),
                    "training_results_through": through,
                    "features_available_at": forecast.timestamp.isoformat(),
                    "feature_availability": "Results downloaded before this recorded forecast; historical release times remain imputed",
                    "provenance": "recorded-pregame"
                    if game.starts_at > forecast.timestamp
                    else "unavailable",
                    "schedule_calculated_fees": True,
                    "actual_paid_fees": False,
                },
                "Recorded independent forecast; no order submission",
                forecast.timestamp,
            )
        return forecast

    @synchronized
    def for_game(self, game, team, *, at=None, model_override=None):
        now = at or utcnow()
        league = game.league
        if game.starts_at <= now or game.status != "scheduled":
            return unavailable_forecast(
                "In-progress/final/canceled games are not supported by the pregame model"
            )
        if league not in self.models:
            return unavailable_forecast("No trained independent league model exists yet")
        model, meta = model_override or (self.models[league], self.metadata[league])
        state = self.states[league]
        vector = state.advanced_vector if meta.get("feature_version") == ADVANCED_VERSION else state.vector
        x = vector(game, team)
        components = model.components(x)[0]
        raw = float(model.raw(x)[0])
        p = float(model.predict(x)[0])
        low, high, n = model.interval(p)
        disagreement = float(np.std(components))
        low = max(0, min(p, low) - disagreement)
        high = min(1, max(p, high) + disagreement)
        opponent = game.away_team if team == game.home_team else game.home_team
        other_x = vector(game, opponent)
        other_p = float(model.predict(other_x)[0])
        other_low, _, other_n = model.interval(other_p)
        other_disagreement = float(np.std(model.components(other_x)[0]))
        # NFL ties pay half, not a full NO win. Opponent strict wins bound full
        # NO payout conservatively; tie and cancellation payouts add no assumed EV.
        no_low = max(0, min(1 - p, other_p, other_low - other_disagreement))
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
            if any(r.status.lower() == "unknown" for r in reports):
                warnings.append(f"{code}: injury status missing for roster players")
            injured.extend(r for r in reports if r.status.lower() not in {"healthy", "active", "unknown"})
        if not any("coverage" in w or "injury status missing" in w for w in warnings):
            quality += 20
        if injured:
            warnings.append(
                "Unresolved injuries cannot be quantified by the current historical-results model"
            )
        minimum_evidence = 100 if meta.get("feature_version") == ADVANCED_VERSION else 30
        if n < minimum_evidence or other_n < minimum_evidence:
            warnings.append("Insufficient independent uncertainty-bin observations")
        last_test = datetime.fromisoformat(meta["walk_forward"][-1]["last_test_date"])
        if (now - last_test).total_seconds() > 365 * 86400:
            warnings.append("Model evaluation is older than one year")
        if not meta["validated"]:
            warnings.append("Held-out calibration/skill validation failed")
        contributions = model.logistic.coef_[0] * x
        ranked = sorted(
            zip(meta.get("features", FEATURES), contributions, strict=True),
            key=lambda pair: abs(pair[1]),
            reverse=True,
        )[:3]
        factors = [
            f"Independent {meta.get('selected_family', 'Elo/logistic/boosted/Bayesian ensemble')} model; outcome {team} wins",
            *[
                f"{name}: reference logistic component contribution {value:+.3f} (not selected-model attribution)"
                for name, value in ranked
            ],
            f"Separate uncertainty data: {n:g} unique games; interval [{low:.3f}, {high:.3f}]; "
            + (
                "13-bin simultaneous exact bounds and week bootstrap, with dependence limitations"
                if minimum_evidence == 100
                else "90% legacy interval"
            ),
            "YES and NO use separate team-win lower bounds; partial tie/fair-price payouts are excluded from expected profit",
            *warnings,
        ]
        return Forecast(
            raw_probability=Decimal(str(raw)),
            calibrated_probability=Decimal(str(p)),
            conservative_probability=Decimal(str(low)),
            no_conservative_probability=min(Decimal(str(no_low)), 1 - Decimal(str(p))),
            no_calibrated_probability=min(Decimal(str(other_p)), 1 - Decimal(str(p))),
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
            "sportsbook_consensus": sportsbook_consensus(game, self.store.records("odds", game.league), now),
        }

    @synchronized
    def status(self):
        return {
            "models": self.metadata,
            "features": FEATURES,
            "feature_schemas": {"v2": FEATURES, "v3": ADVANCED_FEATURES},
            "price_inputs_used": False,
        }
