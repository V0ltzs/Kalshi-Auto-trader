"""CI-only bridge to matching official PostgreSQL clients in an owned test container."""

import os
import re
import subprocess
import sys


def main():
    tool, *args = sys.argv[1:]
    container = os.environ["TEST_POSTGRES_CONTAINER"]
    if tool not in {"pg_dump", "pg_restore"} or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", container):
        raise SystemExit("Explicit owned test container and pg_dump/pg_restore required")
    env = dict(os.environ)
    for key in ["DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"]:
        env.pop(key, None)
    env.update(PGHOST="127.0.0.1", PGPORT="5432")
    cmd = ["docker", "--host=unix:///var/run/docker.sock", "exec", "-i"]
    for key in ["PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGOPTIONS", "PGCONNECT_TIMEOUT"]:
        if key in env:
            cmd += ["-e", key]
    cmd += [container, tool]
    if tool == "pg_dump":
        pos = args.index("--file")
        target = args[pos + 1]
        with open(target, "wb") as output:
            subprocess.run(
                cmd + args[:pos] + args[pos + 2 :], env=env, stdout=output, check=True, timeout=180
            )
    else:
        with open(args[-1], "rb") as source:
            subprocess.run(cmd + args[:-1], env=env, stdin=source, check=True, timeout=180)


if __name__ == "__main__":
    main()
