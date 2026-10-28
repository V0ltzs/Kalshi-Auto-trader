"""Prespecified exploratory hypotheses; outcomes never rewrite model features."""

import numpy as np
from scipy.stats import beta, fisher_exact


def pattern_report(rows, probabilities=None):
    # Fixed hypotheses, home target only: two team rows cannot double sample size.
    indices = [i for i, r in enumerate(rows) if r["x"][6] > 0]
    data = [rows[i] for i in indices]
    tests = [
        ("rest_advantage", "Does positive pregame rest difference associate with home wins?", 5, 0),
        ("recent_rating", "Does a positive past-only Elo difference associate with home wins?", 0, 0),
        ("recent_form", "Does positive recent-five margin difference associate with home wins?", 9, 0),
        ("schedule_burden", "Does a higher seven-day game burden associate with home wins?", 12, 0),
    ]
    findings = []

    def effect(subset, column, threshold):
        a = [r for r in subset if r["x"][column] > threshold]
        b = [r for r in subset if r["x"][column] <= threshold]
        wa, wb = sum(r["y"] for r in a), sum(r["y"] for r in b)
        if not a or not b:
            return {
                "games": len(subset),
                "group_a": len(a),
                "group_b": len(b),
                "effect": None,
                "interval_95": None,
                "p": None,
            }

        def bounds(w, n):
            return (
                float(beta.ppf(0.0125, w, n - w + 1)) if w else 0,
                float(beta.ppf(0.9875, w + 1, n - w)) if w < n else 1,
            )

        al, au = bounds(wa, len(a))
        bl, bu = bounds(wb, len(b))
        return {
            "games": len(subset),
            "group_a": len(a),
            "group_b": len(b),
            "effect": wa / len(a) - wb / len(b),
            "interval_95": [al - bu, au - bl],
            "p": float(fisher_exact([[wa, len(a) - wa], [wb, len(b) - wb]]).pvalue),
        }

    for name, hypothesis, column, threshold in tests:
        report = effect(data, column, threshold)
        report.update(
            name=name,
            hypothesis=hypothesis,
            exploratory=True,
            dataset="Pregame features in chronological historical test blocks; retrospective release times imputed",
            by_season=[
                {"season": s, **effect([r for r in data if r["season"] == s], column, threshold)}
                for s in sorted({r["season"] for r in data})
            ],
            out_of_sample="Held-out retrospective observations, not untouched forward confirmation",
            improves_champion=None,
            causal_or_profitability_evidence=False,
        )
        if probabilities is not None:
            p = np.array(probabilities)[indices]
            report["cohort_brier"] = {
                str(group): float(
                    np.mean(
                        [
                            (p[i] - r["y"]) ** 2
                            for i, r in enumerate(data)
                            if (r["x"][column] > threshold) == group
                        ]
                    )
                )
                if any((r["x"][column] > threshold) == group for r in data)
                else None
                for group in [True, False]
            }
        findings.append(report)
    previous = 0
    ordered = sorted([r for r in findings if r["p"] is not None], key=lambda r: r["p"])
    for i, row in enumerate(ordered):
        previous = max(previous, min(1, (len(ordered) - i) * row["p"]))
        row["holm_adjusted_p"] = previous
    return {
        "findings": findings,
        "multiple_comparisons": "Holm correction across the four fixed available-feature hypotheses",
        "limits": [
            "Repeated teams/schedules violate independent-game assumptions; intervals and Fisher tests are exploratory",
            "No correlation proves causal advantage or profitable trading",
            "Roster-change, injuries, lineups, weather and market-discrepancy hypotheses require authorized point-in-time evidence",
        ],
    }
