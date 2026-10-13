"""Create local development configuration without overwriting existing settings."""

import secrets
from pathlib import Path

path = Path(".env")
try:
    with path.open("x") as handle:
        handle.write("DATABASE_URL=sqlite:///./paper.db\nPAPER_INITIAL_CASH=1000.00\n")
        handle.write("CONTROL_TOKEN=" + secrets.token_urlsafe(32) + "\n")
    path.chmod(0o600)
    print("Created ignored .env with a random local control token. Keep it private.")
except FileExistsError:
    print("Existing .env preserved.")
