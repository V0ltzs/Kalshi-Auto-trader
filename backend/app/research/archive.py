"""Content-addressed research evidence. No account API, keys, or mutable aliases."""

import hashlib
import json
from pathlib import Path

from ..domain import utcnow


class EvidenceArchive:
    def __init__(self, directory):
        self.directory = Path(directory) / "execution"

    def save(self, kind, payload, source, observed_at=None):
        if kind not in {"books", "decisions", "settlements", "candles", "fees", "cutoff", "markets"}:
            raise ValueError("Unsupported evidence kind")
        record = {
            "schema_version": 1,
            "kind": kind,
            "source": source,
            "observed_at": (observed_at or utcnow()).isoformat(),
            "payload": payload,
        }
        content = json.dumps(record, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(content.encode()).hexdigest()
        folder = self.directory / kind
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (digest + ".json")
        if not path.exists():
            temp = folder / (digest + ".tmp")
            temp.write_text(content)
            temp.replace(path)
        return {"sha256": digest, "file": str(path)}

    @staticmethod
    def read(path):
        path = Path(path)
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != path.stem:
            raise ValueError("Evidence checksum mismatch")
        return json.loads(content)
