"""Exercise maintenance failure/restart behavior using fake Compose, never a DB."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "running,fails,prune,export",
    [
        (True, False, False, False),
        (False, False, False, False),
        (True, True, False, False),
        (True, False, True, False),
        (True, False, False, True),
    ],
)
def test_backup_restarts_only_previously_running_backend(tmp_path, running, fails, prune, export):
    root = tmp_path / "checkout"
    deploy = root / "deploy"
    deploy.mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "deploy/oracle-backup.sh"
    shutil.copy2(source, deploy / source.name)
    fake = deploy / "oracle-compose.sh"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$CALLS"\n'
        'if [[ "$1" == ps && "$WAS_RUNNING" == yes ]]; then echo backend; fi\n'
        'if [[ "$1" == run && "$FAIL_BACKUP" == yes ]]; then exit 7; fi\n'
    )
    fake.chmod(0o700)
    calls = tmp_path / "calls"
    export_dir = tmp_path / "private-export"
    export_dir.mkdir(mode=0o700)
    result = subprocess.run(
        ["bash", str(deploy / source.name)],
        env=dict(
            os.environ,
            CALLS=str(calls),
            WAS_RUNNING="yes" if running else "no",
            FAIL_BACKUP="yes" if fails else "no",
            KALSHI_BACKUP_LOCK_FILE=str(tmp_path / "lock"),
            KALSHI_BACKUP_PRUNE_VERIFIED="true" if prune else "false",
            KALSHI_BACKUP_EXPORT_DIRECTORY=str(export_dir) if export else "",
        ),
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == (7 if fails else 0)
    recorded = calls.read_text().splitlines()
    assert recorded[1] == "stop backend"
    assert recorded[2].endswith("python scripts/recovery.py backup" + (" --prune" if prune else ""))
    assert any(row.startswith("cp backend:") for row in recorded) is export
    assert ("up -d --no-deps backend" in recorded) is running
    assert not any("start" in row.split() or "halt" in row.split() for row in recorded)


def test_insecure_export_configuration_fails_before_stopping_backend(tmp_path):
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    source = Path(__file__).resolve().parents[2] / "deploy/oracle-backup.sh"
    shutil.copy2(source, deploy / source.name)
    calls = tmp_path / "calls"
    fake = deploy / "oracle-compose.sh"
    fake.write_text('#!/bin/sh\necho invoked > "$CALLS"\n')
    fake.chmod(0o700)
    target = tmp_path / "public-export"
    target.mkdir(mode=0o755)
    target.chmod(0o755)  # Explicitly defeat restrictive umask from prior recovery tests.
    result = subprocess.run(
        ["bash", str(deploy / source.name)],
        capture_output=True,
        timeout=10,
        env=dict(
            os.environ,
            CALLS=str(calls),
            KALSHI_BACKUP_LOCK_FILE=str(tmp_path / "lock"),
            KALSHI_BACKUP_PRUNE_VERIFIED="false",
            KALSHI_BACKUP_EXPORT_DIRECTORY=str(target),
        ),
    )
    assert result.returncode != 0 and not calls.exists()
