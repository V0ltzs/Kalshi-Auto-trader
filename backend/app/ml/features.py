from collections import defaultdict, deque
from itertools import groupby

import numpy as np

FEATURES = [
    "elo_difference",
    "recent_margin_difference",
    "recent_scoring_difference",
    "recent_defense_difference",
    "recent_win_rate_difference",
    "rest_difference",
    "home_advantage",
    "experience",
    "bayesian_strength_difference",
]
VERSION = "sports-results-v2"


class FeatureState:
    def __init__(self, league):
        self.league = league
        self.ratings = defaultdict(lambda: 1500.0)
        self.history = defaultdict(lambda: deque(maxlen=20))
        self.last_played = {}
        self.last_available = {}

    def vector(self, game, team):
        other = game.away_team if team == game.home_team else game.home_team

        def summary(code):
            h = self.history[code]
            if not h:
                return (0.0, 0.0, 0.0, 0.5)
            return tuple(sum(row[i] for row in h) / len(h) for i in range(4))

        mine, theirs = summary(team), summary(other)

        def rest(code):
            return (
                min(14, max(0, (game.starts_at - self.last_played[code]).total_seconds() / 86400))
                if code in self.last_played
                else 14
            )

        import math

        def beta_strength(code):
            history = self.history[code]
            wins = sum(row[3] for row in history)
            # Beta(2,2) prior; posterior log odds from actual previous outcomes.
            return math.log((wins + 2) / (len(history) - wins + 2))

        divisor = 20 if self.league == "NBA" else 14
        return np.array(
            [
                (self.ratings[team] - self.ratings[other]) / 400,
                (mine[0] - theirs[0]) / divisor,
                (mine[1] - theirs[1]) / divisor,
                (mine[2] - theirs[2]) / divisor,
                mine[3] - theirs[3],
                (rest(team) - rest(other)) / 14,
                0 if game.neutral else (1 if team == game.home_team else -1),
                min(len(self.history[team]), len(self.history[other]), 20) / 20,
                beta_strength(team) - beta_strength(other),
            ],
            dtype=float,
        )

    def update(self, game):
        a, b = game.home_team, game.away_team
        advantage = 0 if game.neutral else (65 if self.league == "NBA" else 50)
        p = 1 / (1 + 10 ** ((self.ratings[b] - self.ratings[a] - advantage) / 400))
        win = 1 if game.home_score > game.away_score else 0 if game.home_score < game.away_score else 0.5
        change = 20 * (win - p)
        self.ratings[a] += change
        self.ratings[b] -= change
        for team, scored, allowed in [
            (a, game.home_score, game.away_score),
            (b, game.away_score, game.home_score),
        ]:
            self.history[team].append((scored - allowed, scored, allowed, float(scored > allowed)))
            self.last_played[team] = game.starts_at
            self.last_available[team] = game.result_available_at


def build_samples(games, league):
    """Replay final results only after their availability; simultaneous games share prior state."""
    games = sorted(
        [g for g in games if g.league == league and g.status == "final"],
        key=lambda g: (g.starts_at, g.game_id),
    )
    state = FeatureState(league)
    pending = []
    samples = []
    for start, batch in groupby(games, key=lambda g: g.starts_at):
        usable = [g for g in pending if g.result_available_at <= start]
        pending = [g for g in pending if g.result_available_at > start]
        for g in sorted(usable, key=lambda g: (g.result_available_at, g.game_id)):
            state.update(g)
        current = list(batch)
        for g in current:
            for team, score, opponent in [
                (g.home_team, g.home_score, g.away_score),
                (g.away_team, g.away_score, g.home_score),
            ]:
                samples.append(
                    {
                        "x": state.vector(g, team),
                        "y": int(score > opponent),
                        "season": g.season,
                        "game_id": g.game_id,
                        "team": team,
                        "starts_at": g.starts_at,
                    }
                )
        pending.extend(current)
    return samples


def state_at(games, league, cutoff):
    state = FeatureState(league)
    eligible = [
        g for g in games if g.league == league and g.status == "final" and g.result_available_at <= cutoff
    ]
    for game in sorted(eligible, key=lambda g: (g.result_available_at, g.game_id)):
        state.update(game)
    return state
