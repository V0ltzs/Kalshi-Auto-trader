"""Explicit reproducible model training, checks, export and trusted restore; no account writes."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

from app.config import Settings
from app.ml.artifacts import export_bundle, restore_bundle
from app.ml.models import load_model
from app.ml.validation import train_validated
from app.sports.store import SportsStore
from app.sports.types import Game
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["train", "verify", "export", "restore"])
    parser.add_argument("--league", choices=["NFL", "NBA", "all"], default="all")
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--report-directory", type=Path, default=Path("research/model-reports"))
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--input", type=Path, help="Frozen games JSONL; requires one explicit --league")
    parser.add_argument("--as-of", help="Aware ISO cutoff; reuse exported metadata configuration.as_of")
    parser.add_argument("--folds", type=int, default=3, choices=[1, 2, 3])
    args = parser.parse_args()
    cfg = Settings()
    directory = args.directory or Path(cfg.research_directory) / "models"
    leagues = ["NFL", "NBA"] if args.league == "all" else [args.league]
    if args.action == "train":
        if args.input and args.league == "all":
            parser.error("A frozen input requires one explicit NFL/NBA --league")
        as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else None
        if as_of and as_of.tzinfo is None:
            parser.error("--as-of must include its UTC offset")
        # Only SELECT statements are used. No PaperEngine/account initialization.
        engine = None if args.input else create_engine(cfg.database_url)
        store = SportsStore(sessionmaker(engine)) if engine is not None else None
        result = {}
        try:
            provenance = (
                {
                    "source": "Frozen normalized Game JSONL; no account database needed",
                    "input_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
                }
                if args.input
                else {
                    "source": "Normalized public SportsRecord games; frozen inputs are included in the model bundle",
                    "feeds": [
                        {k: r.get(k) for k in ["source", "observed_at", "status", "source_url", "sha256"]}
                        for r in store.status()["feeds"]
                        if r.get("status") == "ok"
                    ],
                }
            )
            for league in leagues:
                meta = train_validated(
                    [
                        Game.model_validate_json(line)
                        for line in args.input.read_text().splitlines()
                        if line.strip()
                    ]
                    if args.input
                    else store.records("game", league),
                    league,
                    directory,
                    provenance=provenance,
                    as_of=as_of,
                    folds=args.folds,
                )
                args.report_directory.mkdir(parents=True, exist_ok=True)
                (args.report_directory / (league.lower() + ".json")).write_text(
                    json.dumps(meta, indent=2) + "\n"
                )
                result[league] = {
                    "model_version": meta["model_version"],
                    "family": meta["selected_family"],
                    "validated": meta["validated"],
                    "pooled": {
                        k: meta["pooled_metrics"][k] for k in ["accuracy", "brier", "log_loss", "games"]
                    },
                }
                print(json.dumps({"completed": league, **result[league]}), flush=True)
        finally:
            if engine is not None:
                engine.dispose()
    elif args.action == "verify":
        result = {
            league: {
                k: m.get(k) for k in ["model_version", "feature_version", "validated", "artifact_sha256"]
            }
            for league in leagues
            for _, m in [load_model(directory, league)]
        }
    elif args.action == "export":
        if not args.bundle:
            parser.error("--bundle output required")
        result = export_bundle(directory, args.bundle, leagues)
    else:
        if not args.bundle or not args.sha256:
            parser.error("Trusted --bundle and independently retained --sha256 required")
        result = restore_bundle(args.bundle, directory, args.sha256)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
