"""Predeclared prospective comparisons, outcome-blind cohorts and sealed final reviews."""

import json
from collections import defaultdict

import numpy as np
from scipy.stats import beta
from scipy.stats import t as student_t
from sqlalchemy import func, select

from ..learning.schema import ModelEntry
from ..learning.storage import digest
from ..ml.evaluation import research_evaluation
from ..ml.validation import evaluate
from ..valuation import aware
from .schema import ForwardEvent, ForwardPrediction, ForwardProtocol, ForwardReview


def summarize(rows, field):
    y = np.array([r["outcome"] for r in rows])
    p = np.array([r[field] for r in rows])
    hits = int(((p >= 0.5) == y).sum())
    n = len(rows)
    interval = [
        float(beta.ppf(0.025, hits, n - hits + 1)) if hits else 0.0,
        float(beta.ppf(0.975, hits + 1, n - hits)) if hits < n else 1.0,
    ]
    by_season = {}
    for season in sorted({r["season"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["season"] == season]
        by_season[str(season)] = evaluate(y[idx], p[idx], [rows[i] for i in idx])
    return evaluate(y, p, rows) | {
        "probability_bands": research_evaluation(y, p, rows),
        "accuracy_nominal_binomial_95": interval,
        "by_season": by_season,
        "missing_or_provisional_input_rate": sum(r.get("provisional", False) for r in rows) / n,
        "accuracy_interval_limit": "Nominal game independence only; repeated-team/week dependence is not removed",
    }


def paired_interval(rows, alpha):
    blocks = defaultdict(list)
    for row in rows:
        delta = (row["candidate"] - row["outcome"]) ** 2 - (row["champion"] - row["outcome"]) ** 2
        blocks[row["starts_at"].isocalendar()[:2]].append(delta)
    values = list(blocks.values())
    sizes, sums = np.array([len(v) for v in values]), np.array([sum(v) for v in values])
    # Fixed family budget, widened at extreme tails by a cluster sandwich interval.
    draws = np.random.default_rng(71).integers(0, len(values), (10000, len(values)))
    means = sums[draws].sum(axis=1) / sizes[draws].sum(axis=1)
    interval = np.quantile(means, [alpha / 2, 1 - alpha / 2]).tolist()
    center = sums.sum() / sizes.sum()
    influences = sums - center * sizes
    se = np.sqrt(len(values) / (len(values) - 1) * np.sum(influences**2)) / sizes.sum()
    margin = student_t.ppf(1 - alpha / 2, len(values) - 1) * se
    return [float(min(interval[0], center - margin)), float(max(interval[1], center + margin))]


def assess_cohorts(rows, protocol):
    """Select predictions before reading their labels. Unresolved early games cannot be skipped."""
    primary, holdout, weeks = [], [], set()
    split = None
    for index, row in enumerate(rows):
        primary.append(row)
        weeks.add(row["starts_at"].isocalendar()[:2])
        if len(primary) >= protocol["primary_games"] and len(weeks) >= protocol["primary_weeks"]:
            split = index + 1
            break
    primary_ready = split is not None
    final_weeks = set()
    if primary_ready:
        last_week = max(r["starts_at"].isocalendar()[:2] for r in primary)
        for row in rows[split:]:
            week = row["starts_at"].isocalendar()[:2]
            if week <= last_week:
                continue
            holdout.append(row)
            final_weeks.add(week)
            if len(holdout) >= protocol["holdout_games"] and len(final_weeks) >= protocol["holdout_weeks"]:
                break
    holdout_ready = (
        len(holdout) >= protocol["holdout_games"] and len(final_weeks) >= protocol["holdout_weeks"]
    )
    resolved = sum(r.get("outcome") is not None for r in primary + holdout)
    result = {
        "status": "insufficient_evidence",
        "frozen": False,
        "primary_games": len(primary),
        "primary_weeks": len(weeks),
        "holdout_games": len(holdout),
        "holdout_weeks": len(final_weeks),
        "resolved_pairs": resolved,
        "missing_outcome_rate": 1 - resolved / max(1, len(primary) + len(holdout)),
        "primary_metrics": None,
        "holdout_metrics": None,
        "paired_intervals": None,
        "independent_model_versions": True,
        "statistical_improvement_supported": False,
        "limits": "Week bootstrap widened by cluster sandwich / Student-t tails; cross-week dependence and approximation limit alpha spending; not an exact error guarantee",
    }
    chosen = primary + holdout
    if not primary_ready or not holdout_ready or any(r.get("outcome") is None for r in chosen):
        return result
    alpha = protocol["alpha"]
    intervals, comparisons = {}, {}
    stable = True
    for label, cohort in [("primary", primary), ("holdout", holdout)]:
        a, b = summarize(cohort, "candidate"), summarize(cohort, "champion")
        comparisons[label] = {"candidate": a, "champion": b}
        intervals[label] = paired_interval(cohort, alpha / 2)
        for season in {r["season"] for r in cohort}:
            block = [r for r in cohort if r["season"] == season]
            if len(block) >= 30:
                stable &= (
                    sum(
                        (r["candidate"] - r["outcome"]) ** 2 - (r["champion"] - r["outcome"]) ** 2
                        for r in block
                    )
                    / len(block)
                    <= 0.02
                )
    improvement = stable and all(
        intervals[k][1] < 0
        and comparisons[k]["candidate"]["log_loss"] < comparisons[k]["champion"]["log_loss"]
        and comparisons[k]["candidate"]["expected_calibration_error"]
        <= min(0.08, comparisons[k]["champion"]["expected_calibration_error"] + 0.01)
        for k in comparisons
    )
    regression = any(
        intervals[k][0] > 0
        and comparisons[k]["candidate"]["log_loss"] > comparisons[k]["champion"]["log_loss"]
        for k in comparisons
    )
    return result | {
        "status": "improvement_supported"
        if improvement
        else "challenger_regression"
        if regression
        else "no_statistically_convincing_difference",
        "frozen": True,
        "statistical_improvement_supported": bool(improvement),
        "primary_metrics": comparisons["primary"],
        "holdout_metrics": comparisons["holdout"],
        "paired_intervals": intervals,
        "alpha_budget": alpha,
        "no_critical_regression": bool(stable),
        "cohort_prediction_ids": [r["ids"] for r in chosen],
        "sample_sha256": digest([{k: str(v) for k, v in r.items()} for r in chosen]),
    }


class ForwardEvaluation:
    def __init__(self, ledger, settings):
        self.ledger, self.learning, self.settings = ledger, ledger.learning, settings
        self.sessions = ledger.sessions

    def register(self):
        with self.learning.registry.tx() as s:
            models = list(
                s.scalars(
                    select(ModelEntry)
                    .where(ModelEntry.status.in_(["shadow", "recommended"]))
                    .order_by(ModelEntry.created_at, ModelEntry.version)
                )
            )
            for entry in models:
                current = self.learning.registry.current(entry.league)
                evidence = json.loads(entry.evidence)
                if (
                    not current
                    or evidence.get("champion_version") != current["version"]
                    or evidence.get("champion_generation") != current["generation"]
                    or s.scalar(select(ForwardProtocol).where(ForwardProtocol.challenger == entry.version))
                ):
                    continue
                index = s.scalar(select(func.count()).select_from(ForwardProtocol)) + 1
                payload = {
                    "primary_games": self.settings.forward_primary_games,
                    "primary_weeks": self.settings.forward_primary_weeks,
                    "holdout_games": self.settings.forward_holdout_games,
                    "holdout_weeks": self.settings.forward_holdout_weeks,
                    "family_index": index,
                    "alpha": 0.05 / (index * (index + 1)),
                    "policy": "Earliest same-cutoff pregame pairs after registration. Fixed primary cohort, then disjoint calendar-week final holdout. No outcome-based skipping or refit.",
                    "minimum_justification": "400 independent binary games imply about +/-4.9 percentage points worst-case nominal accuracy precision; weekly dependence widens uncertainty. These floors do not guarantee power or tail calibration.",
                }
                s.add(
                    ForwardProtocol(
                        key=digest([entry.version, current]),
                        league=entry.league,
                        challenger=entry.version,
                        champion=current["version"],
                        generation=current["generation"],
                        registered_at=self.ledger.now(),
                        payload=json.dumps(payload),
                    )
                )
                s.flush()

    def pairs(self, protocol):
        with self.sessions() as s:
            rows = list(
                s.scalars(
                    select(ForwardPrediction)
                    .where(
                        ForwardPrediction.league == protocol.league,
                        ForwardPrediction.validity == "pregame_model_prediction",
                        ForwardPrediction.model_version.in_([protocol.champion, protocol.challenger]),
                        ForwardPrediction.issued_at >= protocol.registered_at,
                    )
                    .order_by(ForwardPrediction.issued_at, ForwardPrediction.key)
                    .limit(10000)
                )
            )
            events = defaultdict(list)
            for row in s.scalars(
                select(ForwardEvent).where(ForwardEvent.prediction_id.in_([r.key for r in rows]))
            ):
                events[row.prediction_id].append(row)
        by_cutoff = defaultdict(dict)
        for row in rows:
            raw = json.loads(row.payload)
            p = raw["prediction"]["calibrated_probability"]
            if (
                aware(row.issued_at) >= aware(row.starts_at)
                or digest(raw) != row.payload_sha256
                or raw["champion_generation"] != protocol.generation
                or p is None
                or not np.isfinite(float(p))
                or not 0 < float(p) < 1
            ):
                continue
            by_cutoff[(row.event_id, row.target_team, aware(row.issued_at))][row.model_version] = (row, raw)
        selected = {}
        for (game_id, team, cutoff), versions in by_cutoff.items():
            if (
                game_id in selected
                or protocol.champion not in versions
                or protocol.challenger not in versions
            ):
                continue
            a, ar = versions[protocol.challenger]
            b, br = versions[protocol.champion]
            outcomes = []
            for row in [a, b]:
                values = events[row.key]
                resolved = [json.loads(e.payload)["outcome"] for e in values if e.kind == "resolved"]
                outcomes.append(
                    resolved[0]
                    if resolved
                    and len(set(resolved)) == 1
                    and not any(e.kind in ["conflict", "invalidated"] for e in values)
                    else None
                )
            outcome = outcomes[0] if outcomes[0] is not None and outcomes[0] == outcomes[1] else None
            selected[game_id] = {
                "game_id": game_id,
                "team": team,
                "starts_at": aware(a.starts_at),
                "cutoff": cutoff,
                "season": ar["season"],
                "outcome": outcome,
                "candidate": float(ar["prediction"]["calibrated_probability"]),
                "champion": float(br["prediction"]["calibrated_probability"]),
                "ids": [a.key, b.key],
                "provisional": ar["prediction"].get("provisional", True)
                or br["prediction"].get("provisional", True),
            }
        return sorted(selected.values(), key=lambda r: (r["cutoff"], r["game_id"]))

    def report(self, protocol):
        with self.sessions() as s:
            frozen = s.get(ForwardReview, protocol.key)
        if frozen:
            result = json.loads(frozen.payload)
            ids = [key for pair in result["cohort_prediction_ids"] for key in pair]
            with self.sessions() as s:
                invalid = s.scalar(
                    select(ForwardEvent.key)
                    .where(
                        ForwardEvent.prediction_id.in_(ids),
                        ForwardEvent.kind.in_(["conflict", "invalidated"]),
                    )
                    .limit(1)
                )
            if invalid:
                return result | {
                    "status": "insufficient_evidence",
                    "statistical_improvement_supported": False,
                    "reason": "A source conflict or audited invalidation occurred after review; frozen original retained",
                }
            return result
        return assess_cohorts(self.pairs(protocol), json.loads(protocol.payload))

    def evaluate(self):
        self.register()
        with self.sessions() as s:
            protocols = list(s.scalars(select(ForwardProtocol)))
        for protocol in protocols:
            result = self.report(protocol)
            if result["frozen"]:
                with self.learning.registry.tx() as s:
                    if not s.get(ForwardReview, protocol.key):
                        s.add(
                            ForwardReview(
                                protocol_id=protocol.key, at=self.ledger.now(), payload=json.dumps(result)
                            )
                        )

    def reports(self):
        with self.sessions() as s:
            protocols = list(
                s.scalars(select(ForwardProtocol).order_by(ForwardProtocol.registered_at.desc()).limit(20))
            )
        return [
            {
                "protocol_id": p.key,
                "league": p.league,
                "challenger": p.challenger,
                "champion": p.champion,
                "registered_at": aware(p.registered_at),
                "requirements": json.loads(p.payload),
                "review": self.report(p),
            }
            for p in protocols
        ]

    def approval_ready(self, version):
        with self.sessions() as s:
            p = s.scalar(select(ForwardProtocol).where(ForwardProtocol.challenger == version))
        if not p:
            return False
        review = self.report(p)
        return review["frozen"] and review["statistical_improvement_supported"]
