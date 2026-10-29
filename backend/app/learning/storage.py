"""Short serialized research transactions and private immutable files."""

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select, text

from ..kalshi import DataUnavailable
from .schema import LearningEvent, LearningState


class LearningRejected(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@contextmanager
def transaction(engine, sessions):
    """Serializes metadata/promotion operations without editing financial rows."""
    with sessions() as s:
        try:
            if engine.dialect.name == "sqlite":
                s.connection().exec_driver_sql("BEGIN IMMEDIATE")
            else:
                # Also fence singleton initialization before the first state row exists.
                s.execute(text("SELECT pg_advisory_xact_lock(74109531)"))
                s.execute(select(LearningState).where(LearningState.id == 1).with_for_update())
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise


def event(session, now, action, league=None, version=None, actor="research-worker", **payload):
    session.add(
        LearningEvent(
            at=now,
            action=action,
            league=league,
            version=version,
            actor=actor,
            payload=json.dumps(payload, sort_keys=True),
        )
    )


def immutable_file(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise DataUnavailable("Artifact symlink destinations are prohibited")
    if path.exists():
        if path.read_bytes() != content:
            raise DataUnavailable("Immutable research artifact already exists with different contents")
        return
    # Publish only complete, fsynced bytes. An interrupted write cannot poison
    # the immutable destination or overwrite a concurrent completed checkpoint.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != content:
                raise DataUnavailable("Concurrent immutable artifact conflict") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
