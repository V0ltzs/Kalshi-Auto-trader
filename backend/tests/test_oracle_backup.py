"""Exercise maintenance failure/restart behavior using fake Compose, never a DB."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("running,fails", [(True, False), (False, False), (True, True)])
def test_backup_restarts_only_previously_running_backend(tmp_path, running, fails):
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
    result = subprocess.run(
        ["bash", str(deploy / source.name)],
        env=dict(
            os.environ,
            CALLS=str(calls),
            WAS_RUNNING="yes" if running else "no",
            FAIL_BACKUP="yes" if fails else "no",
            KALSHI_BACKUP_LOCK_FILE=str(tmp_path / "lock"),
        ),
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == (7 if fails else 0)
    recorded = calls.read_text().splitlines()
    assert recorded[1] == "stop backend"
    assert recorded[2].endswith("python scripts/recovery.py backup")
    assert ("up -d --no-deps backend" in recorded) is running
    assert not any("prune" in row or "start" in row or "halt" in row for row in recorded)
