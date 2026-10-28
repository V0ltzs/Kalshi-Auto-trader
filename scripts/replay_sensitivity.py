"""Cost/depth/latency checks using immutable actual recorded books, never candle depth."""

import argparse
import json
from decimal import Decimal as D
from pathlib import Path

from app.domain import utcnow
from app.research.archive import EvidenceArchive
from app.research.dataset import load_recorded_archive
from app.research.replay import ReplayDataset, replay
from fastapi.encoders import jsonable_encoder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, required=True, help="Research directory containing execution/"
    )
    parser.add_argument(
        "--input", type=Path, help="Optional audited ReplayDataset JSON instead of all recorded decisions"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    archive = EvidenceArchive(args.directory)
    if args.input:
        dataset = ReplayDataset.model_validate_json(args.input.read_text())
        coverage = {"source": "User supplied audited dataset; content-addressed provenance still required"}
    else:
        dataset, coverage = load_recorded_archive(archive)
    runs = []
    if dataset.decisions:
        for latency in [0, 250, 1000, 3000]:
            for depth in [D(1), D(".5"), D(".1")]:
                r = replay(dataset, latency_ms=latency, depth_fraction=depth, archive=archive)
                runs.append(
                    {
                        k: r[k]
                        for k in [
                            "latency_ms",
                            "depth_fraction",
                            "max_slippage_per_contract",
                            "decisions",
                            "fills",
                            "fees",
                            "settled_trades",
                            "complete_settlement_coverage",
                            "net_profit_after_entry_fees",
                            "return_on_initial_cash",
                            "rejections",
                            "profitability_supported",
                        ]
                    }
                )
    report = {
        "checked_at": utcnow().isoformat(),
        "live_enabled": False,
        "mode": "paper",
        "evidence_mode": "actual-recorded",
        "coverage": coverage,
        "scenarios": runs,
        "profitability_supported": False,
        "baseline": {
            "strategy": "no trade",
            "return_on_initial_cash": "0",
            "interpretation": "Reference only, not observed strategy profitability",
        },
        "limits": [
            "95% conservative probability, 2% net ROI and original capital/risk gates remain fixed in every scenario",
            "Latency uses only actually recorded arrival-time prices; missing snapshots are never interpolated",
            "Depth stress only reduces displayed executable contracts; queue and hidden cancellations are unknown",
            "Fees use archived verified schedules and conservative cent rounding; actual account paid fees unavailable",
            "No complete settlement coverage or no fills means historical net profit and ROI are unavailable",
            "This short recording cannot establish multi-season executable profitability",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(jsonable_encoder(report), indent=2) + "\n")
    print(
        json.dumps(
            {
                "scenarios": len(runs),
                "coverage": coverage,
                "fills": [r["fills"] for r in runs],
                "profitability_supported": False,
            }
        )
    )


if __name__ == "__main__":
    main()
