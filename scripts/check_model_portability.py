"""Offline check of trusted model bytes across CPU architectures. Does not open a DB."""

import argparse
import hashlib
import json
from pathlib import Path

from app.ml.portability import reference, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["record", "verify"])
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument(
        "--model", action="append", help="LEAGUE:immutable-version; repeat for champions/shadows"
    )
    parser.add_argument("--sha256", help="Independently retained trusted reference checksum")
    args = parser.parse_args()
    if args.action == "record":
        if not args.model:
            parser.error("Explicit trusted champion/shadow versions required")
        data = reference(args.models, [tuple(value.split(":", 1)) for value in args.model])
        with args.reference.open("x") as output:
            output.write(json.dumps(data, indent=2) + "\n")
        print("Reference SHA256:", hashlib.sha256(args.reference.read_bytes()).hexdigest())
    else:
        if not args.sha256:
            parser.error("Independently trusted reference checksum required")
        print(json.dumps(verify(args.models, args.reference, args.sha256)))


if __name__ == "__main__":
    main()
