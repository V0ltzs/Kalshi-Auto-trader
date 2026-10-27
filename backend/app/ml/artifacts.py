"""Trusted local model bundles. SHA-256 is required before restoring serialized models."""

import hashlib
import io
import json
import re
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from ..kalshi import DataUnavailable
from .models import load_model

MAX_BYTES = 200 * 1024 * 1024


def safe_name(name):
    p = PurePosixPath(name)
    if (
        p.is_absolute()
        or len(p.parts) != 1
        or name in {".", ".."}
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,240}", name)
    ):
        raise DataUnavailable("Unsafe model bundle path")
    return name


def export_bundle(directory, output, leagues=("NFL", "NBA")):
    directory, output = Path(directory), Path(output)
    files, versions = {}, {}
    for league in leagues:
        _, meta = load_model(directory, league)
        version = safe_name(meta["model_version"])
        versions[league] = version
        pointer = directory / (league.lower() + ".active.json")
        names = [version + ".joblib", version + ".json", meta["oos_predictions"]["file"]]
        if meta.get("training_input"):
            names.append(meta["training_input"]["file"])
        if pointer.exists():
            names.append(pointer.name)
        else:
            names += [league.lower() + ".joblib", league.lower() + ".json"]
        for name in names:
            name = safe_name(name)
            files[name] = (directory / name).read_bytes()
    manifest = {
        "schema_version": 1,
        "model_versions": versions,
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
        "trust": "Restore only a locally trained bundle with its independently retained SHA256; checksums alone do not make untrusted pickle safe",
    }
    files["manifest.json"] = json.dumps(manifest, sort_keys=True, indent=2).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, "w:gz") as archive:
        for name, content in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o600
            archive.addfile(info, io.BytesIO(content))
    return {
        "file": str(output),
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "models": versions,
        "files": len(files),
    }


def restore_bundle(bundle, directory, expected_sha256):
    bundle, directory = Path(bundle), Path(directory)
    if (
        not re.fullmatch(r"[a-f0-9]{64}", expected_sha256)
        or bundle.stat().st_size > MAX_BYTES
        or hashlib.sha256(bundle.read_bytes()).hexdigest() != expected_sha256
    ):
        raise DataUnavailable("Trusted model bundle SHA256 mismatch or size limit exceeded")
    files = {}
    with tarfile.open(bundle, "r:gz") as archive:
        members = archive.getmembers()
        if len(members) > 100 or sum(m.size for m in members) > MAX_BYTES:
            raise DataUnavailable("Model bundle expansion limit exceeded")
        for member in members:
            name = safe_name(member.name)
            if not member.isfile() or name in files:
                raise DataUnavailable("Model bundle must contain unique regular files only")
            files[name] = archive.extractfile(member).read()
    try:
        manifest = json.loads(files.pop("manifest.json"))
        if manifest["schema_version"] != 1 or set(files) != set(manifest["files"]):
            raise DataUnavailable("Model bundle manifest mismatch")
        for name, content in files.items():
            if hashlib.sha256(content).hexdigest() != manifest["files"][name]:
                raise DataUnavailable("Model bundle member checksum mismatch")
        if not manifest["model_versions"] or not set(manifest["model_versions"]) <= {"NFL", "NBA"}:
            raise DataUnavailable("Unsupported model bundle leagues")
    except (KeyError, ValueError, TypeError):
        raise DataUnavailable("Invalid model bundle manifest") from None
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="verified-models-", dir=directory.parent) as scratch:
        stage = Path(scratch)
        for name, content in files.items():
            (stage / name).write_bytes(content)
        for league, version in manifest["model_versions"].items():
            _, meta = load_model(stage, league)
            if meta["model_version"] != version:
                raise DataUnavailable("Bundle model version mismatch")
        directory.mkdir(parents=True, exist_ok=True)
        # Preserve immutable versions; pointers are promoted only after all checks.
        names = sorted(files, key=lambda n: n.endswith(".active.json"))
        for name in names:
            target = directory / name
            if target.is_symlink():
                raise DataUnavailable("Model restore refuses symlink destinations")
            if (
                target.exists()
                and name
                not in {
                    "nfl.active.json",
                    "nba.active.json",
                    "nfl.json",
                    "nba.json",
                    "nfl.joblib",
                    "nba.joblib",
                }
                and target.read_bytes() != files[name]
            ):
                raise DataUnavailable("Restore cannot overwrite a different immutable model version")
        for name in names:
            temp = directory / (name + ".restore-tmp")
            temp.write_bytes(files[name])
            temp.replace(directory / name)
    return {
        "restored": manifest["model_versions"],
        "files": len(files),
        "verified_bundle_sha256": expected_sha256,
    }
