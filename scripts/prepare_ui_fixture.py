"""Explicit SYNTHETIC, isolated CI browser setup. Never run against deployment artifacts."""

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, required=True, help="NEW isolated CI research directory only"
    )
    args = parser.parse_args()
    root = args.directory.resolve()
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    # Reuse the explicitly labeled, offline synthetic fixture used by backend safety tests.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/tests"))
    from test_learning_models import write_test_model
    from test_phase5_models import fitted

    raw = root / "synthetic-source"
    raw.mkdir(mode=0o700)
    source, _, _ = fitted.__wrapped__(SimpleNamespace(mktemp=lambda _: raw))
    meta, sha = write_test_model(source, root / "models", "nfl-SYNTHETIC-CI-browser-fixture")
    (root / "models/nfl.active.json").write_text(
        json.dumps({"model_version": meta["model_version"], "metadata_sha256": sha})
    )
    (root / "SYNTHETIC-ONLY.txt").write_text(
        "ISOLATED UI CONTROL TESTS ONLY. No real model performance or forward evidence. Never deploy these artifacts.\n"
    )
    print(
        "Synthetic NFL UI fixture ready in the explicitly requested new test directory; no account modified"
    )


if __name__ == "__main__":
    main()
