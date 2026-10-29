"""Private stopped-service DB/artifact backups and refuse-overwrite verified restoration."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import Integer, MetaData, Table, create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url

from .database import Audit, Base, BotState
from .domain import utcnow
from .forward.schema import MaintenanceRun
from .learning.schema import LearningJob, LearningState, ModelEntry
from .ml.models import load_model
from .valuation import aware


class RecoveryError(ValueError):
    pass


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(value):
    if isinstance(value, datetime):
        return aware(value).isoformat()
    return str(value) if value is not None else None


def fingerprints(engine):
    result = {}
    meta = MetaData()
    with engine.connect() as conn:
        for name in sorted(inspect(conn).get_table_names()):
            table = Table(name, meta, autoload_with=conn)
            order = list(table.primary_key.columns) or list(table.columns)
            sha = hashlib.sha256()
            count = 0
            for row in conn.execute(select(table).order_by(*order)).mappings():
                sha.update(
                    json.dumps({k: canonical(v) for k, v in row.items()}, sort_keys=True).encode() + b"\n"
                )
                count += 1
            result[name] = {"rows": count, "sha256": sha.hexdigest()}
    return result


def require_stopped(engine):
    with engine.connect() as conn:
        for cls in [BotState, LearningState]:
            row = conn.execute(select(cls.__table__).where(cls.id == 1)).mappings().first()
            if row and row["owner"] and row["lease_until"] and aware(row["lease_until"]) > utcnow():
                raise RecoveryError("Stop backend and all training children gracefully before backup")
            if cls is BotState and row and row["enabled"]:
                raise RecoveryError("Paper authority must be OFF before backup; never reset a halt")
        if conn.execute(select(LearningJob.id).where(LearningJob.status == "running").limit(1)).first():
            raise RecoveryError("Recover/checkpoint active training before backup")


def postgres_command(tool, url, extra):
    url = make_url(url)
    env = dict(os.environ)
    for field in ["CONTROL_TOKEN", "ODDS_API_KEY", "SPORTSDATAIO_API_KEY"]:
        env.pop(field, None)
    env.update(
        PGHOST=url.host or "localhost",
        PGPORT=str(url.port or 5432),
        PGUSER=url.username or "",
        PGPASSWORD=url.password or "",
        PGDATABASE=url.database or "",
        PGCONNECT_TIMEOUT="5",
    )
    for key, name in [
        ("sslmode", "PGSSLMODE"),
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
        ("options", "PGOPTIONS"),
    ]:
        if key in url.query:
            env[name] = url.query[key]
    try:
        result = subprocess.run(
            [tool, *extra],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RecoveryError(
            "PostgreSQL backup/restore tool unavailable or timed out; inspect private service logs"
        ) from None
    if result.returncode:
        raise RecoveryError("PostgreSQL backup/restore tool failed; source data preserved")


def record_run(engine, kind, payload):
    if "maintenance_runs" in inspect(engine).get_table_names():
        with engine.begin() as conn:
            conn.execute(
                MaintenanceRun.__table__.insert().values(
                    key=uuid.uuid4().hex,
                    kind=kind,
                    at=utcnow(),
                    status="verified",
                    payload=json.dumps(payload),
                )
            )


def private_files(root):
    files = {}
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise RecoveryError("A real private research directory is required")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise RecoveryError("Artifact symlinks are prohibited in backups")
        if path.is_file():
            if path.name.startswith(".env") or path.suffix in [".pem", ".key"]:
                raise RecoveryError("Credential-like file found in research; keep secrets outside artifacts")
            files[str(path.relative_to(root))] = {"bytes": path.stat().st_size, "sha256": sha256(path)}
    return files


def relocate_queued_inputs(engine, old_root, new_root):
    changed = 0
    old_root, new_root = Path(old_root), Path(new_root).resolve()
    with engine.begin() as conn:
        for row in conn.execute(
            select(LearningJob.__table__).where(LearningJob.status == "queued")
        ).mappings():
            payload = json.loads(row["payload"])
            original = Path(payload["input_file"])
            if not original.is_relative_to(old_root):
                raise RecoveryError("Queued input is outside the verified source research directory")
            target = new_root / original.relative_to(old_root)
            if not target.is_file() or sha256(target) != payload["input_sha256"]:
                raise RecoveryError("Queued training input failed relocation integrity verification")
            payload["input_file"] = str(target)
            conn.execute(
                LearningJob.__table__.update()
                .where(LearningJob.id == row["id"])
                .values(payload=json.dumps(payload))
            )
            changed += 1
        if changed:
            conn.execute(
                Audit.__table__.insert().values(
                    timestamp=utcnow(),
                    action="recovery_job_relocation",
                    detail=json.dumps({"queued_inputs_verified_and_relocated": changed}),
                )
            )
    return changed


def copy_sqlite(source_path, source_research, target_url, target_research):
    """Copy into an EMPTY PostgreSQL DB; leave the stopped SQLite source read-only."""
    from .database import make_database

    source_path = Path(source_path).resolve()
    if not source_path.is_file():
        raise RecoveryError("An existing stopped SQLite source is required")
    url = make_url(target_url)
    if url.get_backend_name() != "postgresql":
        raise RecoveryError("An EMPTY PostgreSQL target is required")
    target = create_engine(url, connect_args={"connect_timeout": 5})
    if (
        inspect(target).get_table_names()
        or inspect(target).get_view_names()
        or Path(target_research).exists()
    ):
        target.dispose()
        raise RecoveryError("Refusing to overwrite target DB or artifact directory")
    target.dispose()
    source = create_engine("sqlite:///file:" + str(source_path) + "?mode=ro&uri=true")
    target = None
    try:
        require_stopped(source)
        original = fingerprints(source)
        files = private_files(source_research)
        target, _ = make_database(url.render_as_string(hide_password=False))
        tables = set(inspect(source).get_table_names()) - {"schema_migrations"}
        if tables - set(Base.metadata.tables):
            raise RecoveryError("Unknown source tables require manual migration review")
        with source.connect() as src, target.begin() as dst:
            for table in Base.metadata.sorted_tables:
                if table.name not in tables:
                    continue
                for batch in src.execute(select(table)).mappings().partitions(500):
                    dst.execute(table.insert(), [dict(r) for r in batch])
                for column in table.primary_key.columns:
                    if isinstance(column.type, Integer):
                        sequence = dst.scalar(
                            text("SELECT pg_get_serial_sequence(:t,:c)"), {"t": table.name, "c": column.name}
                        )
                        if sequence:
                            maximum = dst.scalar(select(func.max(column)))
                            dst.execute(
                                text("SELECT setval(CAST(:s AS regclass),:v,:called)"),
                                {
                                    "s": sequence,
                                    "v": max(1, maximum or 1),
                                    "called": bool(maximum and maximum >= 1),
                                },
                            )
        copied = fingerprints(target)
        if any(original[t] != copied[t] for t in tables) or fingerprints(source) != original:
            raise RecoveryError("Copy fingerprint mismatch; source untouched, quarantine new target")
        shutil.copytree(source_research, target_research)
        if private_files(target_research) != files:
            raise RecoveryError("Copied artifact hashes differ; source untouched")
        for p in [Path(target_research), *Path(target_research).rglob("*")]:
            p.chmod(0o700 if p.is_dir() else 0o600)
        relocated = relocate_queued_inputs(target, Path(source_research).resolve(), target_research)
        return {
            "source_unchanged": True,
            "tables_copied": len(tables),
            "artifacts_verified": len(files),
            "queued_inputs_relocated": relocated,
            "financial_rows_verified": True,
            "paper_must_boot_off": True,
        }
    finally:
        source.dispose()
        if target is not None:
            target.dispose()


def backup(engine, research, directory, retention=7, prune=False):
    require_stopped(engine)
    if any(p.is_symlink() for root in [Path(research), Path(directory)] for p in [root, *root.parents]):
        raise RecoveryError("Backup and artifact symlink paths are prohibited")
    if engine.dialect.name == "postgresql":
        schemas = {
            s
            for s in inspect(engine).get_schema_names()
            if not s.startswith("pg_") and s != "information_schema"
        }
        if schemas != {"public"} or engine.url.query.get("options"):
            raise RecoveryError("PostgreSQL backups require a dedicated public-schema database")
    research, directory = Path(research).resolve(), Path(directory).resolve()
    if directory == research or research in directory.parents or directory in research.parents:
        raise RecoveryError("Backup and artifact directories must be disjoint")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if directory.is_symlink() or any(p.is_symlink() for p in directory.parents):
        raise RecoveryError("Backup symlink paths are prohibited")
    destination = directory / (
        "phase7-backup-" + utcnow().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    )
    destination.mkdir(mode=0o700)
    original = fingerprints(engine)
    files = private_files(research)
    dbfile = destination / ("database.dump" if engine.dialect.name == "postgresql" else "database.sqlite")
    if engine.dialect.name == "postgresql":
        postgres_command(
            "pg_dump", engine.url, ["--format=custom", "--no-owner", "--no-acl", "--file", str(dbfile)]
        )
    elif engine.dialect.name == "sqlite":
        source = sqlite3.connect("file:" + str(Path(engine.url.database).resolve()) + "?mode=ro", uri=True)
        target = sqlite3.connect(dbfile)
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
    else:
        raise RecoveryError("Unsupported backup database")
    dbfile.chmod(0o600)
    artifact_root = destination / "research"
    artifact_root.mkdir(mode=0o700)
    for name in files:
        out = artifact_root / name
        out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(research / name, out)
        out.chmod(0o600)
    if (
        private_files(artifact_root) != files
        or private_files(research) != files
        or fingerprints(engine) != original
    ):
        raise RecoveryError(
            "Source changed during stopped-service backup; incomplete backup retained for diagnosis"
        )
    manifest = {
        "schema_version": 1,
        "created_at": utcnow().isoformat(),
        "database_backend": engine.dialect.name,
        "database_file": dbfile.name,
        "database_sha256": sha256(dbfile),
        "tables": original,
        "files": files,
        "scope": "Private complete stopped-service metadata and research artifacts; no credentials",
        "research_source_root": str(research),
        "paper_must_boot_off": True,
        "automatic_promotion": False,
    }
    path = destination / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    path.chmod(0o600)
    checksum = sha256(path)
    record_run(
        engine,
        "backup",
        {
            "backup_id": destination.name,
            "created_at": manifest["created_at"],
            "manifest_sha256": checksum,
            "artifacts": len(files),
            "restoration_verified": False,
        },
    )
    if prune:
        if retention < 2:
            raise RecoveryError("Keep at least two complete backups")
        completed = sorted(
            (
                p
                for p in directory.glob("phase7-backup-*")
                if not p.is_symlink()
                and (p / "manifest.json").is_file()
                and (p / "restore-verified.json").is_file()
            ),
            reverse=True,
        )
        for old in completed[retention:]:
            if old.parent == directory and old != destination:
                shutil.rmtree(old)
    return {"directory": str(destination), "manifest_sha256": checksum, "artifacts": len(files)}


def restore(directory, trusted_sha256, target_url, target_research):
    directory = Path(directory)
    if directory.is_symlink() or sha256(directory / "manifest.json") != trusted_sha256:
        raise RecoveryError("Independent trusted manifest checksum required")
    manifest = json.loads((directory / "manifest.json").read_text())
    expected_file = "database.dump" if manifest["database_backend"] == "postgresql" else "database.sqlite"
    if (
        manifest["database_file"] != expected_file
        or sha256(directory / expected_file) != manifest["database_sha256"]
    ):
        raise RecoveryError("Database backup integrity failed")
    if private_files(directory / "research") != manifest["files"]:
        raise RecoveryError("Research backup integrity failed")
    research = Path(target_research)
    if research.exists() or research.is_symlink() or any(p.is_symlink() for p in research.parents):
        raise RecoveryError("Restore only into a NEW artifact directory")
    url = make_url(target_url)
    if url.get_backend_name() != manifest["database_backend"]:
        raise RecoveryError("Cross-database conversion is a separate migration; restore the same backend")
    if url.get_backend_name() == "sqlite" and Path(url.database).exists():
        raise RecoveryError("Restore only into a NEW database")
    engine = create_engine(
        url, connect_args={"connect_timeout": 5} if url.get_backend_name() == "postgresql" else {}
    )
    try:
        if inspect(engine).get_table_names() or inspect(engine).get_view_names():
            raise RecoveryError("Refusing to overwrite a nonempty database")
        if url.get_backend_name() == "postgresql":
            postgres_command(
                "pg_restore",
                url,
                [
                    "--exit-on-error",
                    "--single-transaction",
                    "--no-owner",
                    "--no-acl",
                    "--dbname",
                    url.database,
                    str(directory / expected_file),
                ],
            )
        else:
            engine.dispose()
            shutil.copyfile(directory / expected_file, url.database)
            Path(url.database).chmod(0o600)
        if fingerprints(engine) != manifest["tables"]:
            raise RecoveryError("Restored table fingerprints differ; quarantine this new target")
        shutil.copytree(directory / "research", research)
        for path in research.rglob("*"):
            path.chmod(0o700 if path.is_dir() else 0o600)
        research.chmod(0o700)
        if private_files(research) != manifest["files"]:
            raise RecoveryError("Restored artifact hashes differ")
        with engine.connect() as conn:
            for row in conn.execute(select(ModelEntry.__table__)).mappings():
                load_model(
                    research / "models",
                    row["league"],
                    version=row["version"],
                    metadata_sha256=row["metadata_sha256"],
                )
            bot = conn.execute(select(BotState.enabled).where(BotState.id == 1)).scalar()
            if bot:
                raise RecoveryError("Restored snapshot contains enabled authority; do not start this target")
        relocated = relocate_queued_inputs(engine, manifest["research_source_root"], research)
        summary = {
            "backup_id": directory.name,
            "manifest_sha256": trusted_sha256,
            "tables_verified": len(manifest["tables"]),
            "artifacts_verified": len(manifest["files"]),
            "financial_rows_unchanged": True,
            "paper_authority_off": True,
            "emergency_halt_preserved": True,
            "model_hashes_verified": True,
            "queued_inputs_relocated": relocated,
        }
        record_run(engine, "restore", summary)
        record_run(
            engine,
            "backup",
            {
                "backup_id": directory.name,
                "manifest_sha256": trusted_sha256,
                "created_at": manifest["created_at"],
                "restoration_verified": True,
            },
        )
        marker = directory / "restore-verified.json"
        marker.write_text(json.dumps({"at": utcnow().isoformat(), **summary}, indent=2) + "\n")
        marker.chmod(0o600)
        return summary
    finally:
        engine.dispose()
