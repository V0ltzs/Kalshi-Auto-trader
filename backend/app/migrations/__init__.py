"""Checksummed, additive migrations. No downgrade, data deletion or silent repair."""

import hashlib
import json
from pathlib import Path

from sqlalchemy import inspect, text

DIRECTORY = Path(__file__).parent
LOCK = 74109537


class MigrationError(RuntimeError):
    pass


def definitions(directory=DIRECTORY):
    return [
        (p, json.loads(p.read_text()), hashlib.sha256(p.read_bytes()).hexdigest())
        for p in sorted(Path(directory).glob("[0-9]*.json"))
    ]


def upgrade(engine, directory=DIRECTORY):
    if engine.dialect.name not in {"sqlite", "postgresql"}:
        raise MigrationError("Only SQLite and PostgreSQL migrations are supported")
    revisions = definitions(directory)
    with engine.connect() as conn:
        try:
            if engine.dialect.name == "sqlite":
                conn.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                conn.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": LOCK})
            conn.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(revision VARCHAR(80) PRIMARY KEY, sha256 VARCHAR(64) NOT NULL, "
                "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            applied = dict(conn.execute(text("SELECT revision, sha256 FROM schema_migrations")).all())
            known = {m["revision"]: sha for _, m, sha in revisions}
            if any(known.get(k) != v for k, v in applied.items()):
                raise MigrationError(
                    "Unknown or changed migration; restore compatible code, do not reset data"
                )
            missing_seen = False
            for _, migration, sha in revisions:
                revision = migration["revision"]
                if revision in applied:
                    if missing_seen:
                        raise MigrationError("Migration history is not a contiguous prefix")
                else:
                    missing_seen = True
                    for statement in migration[engine.dialect.name]:
                        conn.exec_driver_sql(statement)
                    conn.execute(
                        text("INSERT INTO schema_migrations(revision,sha256) VALUES (:r,:s)"),
                        {"r": revision, "s": sha},
                    )
                inspector = inspect(conn)
                for table, expected in migration["columns"].items():
                    actual = {c["name"]: c for c in inspector.get_columns(table)}
                    keys = set(inspector.get_pk_constraint(table)["constrained_columns"])
                    if any(
                        c["name"] not in actual
                        or (c["primary_key"] != (c["name"] in keys))
                        or (not c["nullable"] and actual[c["name"]]["nullable"] and not c["primary_key"])
                        for c in expected
                    ):
                        raise MigrationError("Existing schema incompatible; manual migration review required")
                    from ..database import Base

                    for c in expected:
                        want = Base.metadata.tables[table].c[c["name"]].type
                        got = actual[c["name"]]["type"]
                        if want._type_affinity != got._type_affinity or any(
                            getattr(want, field, None) != getattr(got, field, None)
                            for field in ["length", "precision", "scale"]
                        ):
                            raise MigrationError("Existing column type incompatible; review migration")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
    return [m["revision"] for _, m, _ in revisions]
