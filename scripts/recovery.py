"""Stopped-service private backup/restore. No account reset or model promotion."""

import argparse
import json
from pathlib import Path

from app.config import Settings
from app.recovery import RecoveryError, backup, copy_sqlite, restore
from sqlalchemy import create_engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore", "copy-sqlite"])
    parser.add_argument("--source-db", type=Path)
    parser.add_argument("--source-research", type=Path)
    parser.add_argument("--directory", type=Path)
    parser.add_argument(
        "--sha256", help="Independently retained trusted manifest checksum, required for restore"
    )
    parser.add_argument("--target-url-file", type=Path, help="Private URL for a new isolated target DB")
    parser.add_argument("--target-research", type=Path)
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Prune only older verified-restorable backups per BACKUP_RETENTION",
    )
    args = parser.parse_args()
    cfg = Settings()
    try:
        if args.action == "backup":
            engine = create_engine(cfg.database_url)
            try:
                result = backup(
                    engine,
                    Path(cfg.research_directory),
                    args.directory or Path(cfg.backup_directory),
                    cfg.backup_retention,
                    args.prune,
                )
            finally:
                engine.dispose()
        elif args.action == "copy-sqlite":
            if not all([args.source_db, args.source_research, args.target_url_file, args.target_research]):
                parser.error(
                    "Copy requires source-db, source-research, target-url-file and NEW target-research"
                )
            result = copy_sqlite(
                args.source_db,
                args.source_research,
                args.target_url_file.read_text().strip(),
                args.target_research,
            )
        else:
            if not all([args.directory, args.sha256, args.target_url_file, args.target_research]):
                parser.error(
                    "Restore requires directory, independently trusted sha256, target-url-file and NEW target-research"
                )
            result = restore(
                args.directory, args.sha256, args.target_url_file.read_text().strip(), args.target_research
            )
        print(json.dumps(result, indent=2))
    except RecoveryError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit(
            "Recovery failed safely; inspect private DB/service logs, never reset source data"
        ) from None


if __name__ == "__main__":
    main()
