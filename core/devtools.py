"""Small cross-platform helpers called by the Makefile (works from cmd.exe, PowerShell, bash).

python -m core.devtools ensure-env   # create .env from .env.example if missing
python -m core.devtools wait-db      # block until the DB is fully initialised
python -m core.devtools job vault [--rebuild]   # run a pipeline job for a human at a terminal

`job` exists because make treats every non-zero exit code as a failure: a job ending with
WARNINGS (exit 2) would print "Error 2" and stop `make pipeline`. For a developer, a warning
should be visible but not blocking, so `job` turns 2 into 0 after a clear message. The real
scheduler (phase 6: UC4 / Airflow) calls the jobs directly and sees the true code.
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import psycopg

from core.config import Role, get_settings


def ensure_env() -> int:
    env, example = Path(".env"), Path(".env.example")
    if env.exists():
        return 0
    shutil.copyfile(example, env)
    print("Created .env from .env.example")
    return 0


def wait_db(timeout_s: float = 90.0) -> int:
    """Wait until the *pipeline* role can connect and AGE is installed.

    The container healthcheck turns green while init scripts still run on a
    temporary server, so we check the end state of the init (role + extension).
    """
    deadline = time.monotonic() + timeout_s
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(**get_settings().conninfo(Role.PIPELINE), connect_timeout=3) as c:
                row = c.execute("SELECT extversion FROM pg_extension WHERE extname = 'age'")
                version = row.fetchone()
                if version:
                    print(f"Database ready (AGE {version[0]})")
                    return 0
        except psycopg.OperationalError as exc:
            last_error = exc
        time.sleep(1.5)
    print(f"Database not ready after {timeout_s:.0f}s: {last_error}", file=sys.stderr)
    return 1


JOBS = {"vault": "vault.__main__", "er": "er.__main__", "graph": "graph.__main__"}


def run_job_for_humans(argv: list[str]) -> int:
    import importlib

    if not argv or argv[0] not in JOBS:
        print(f"usage: python -m core.devtools job {{{'|'.join(JOBS)}}} [args]", file=sys.stderr)
        return 1
    code = importlib.import_module(JOBS[argv[0]]).main(argv[1:])
    if code == 2:
        print(f">>> job {argv[0]}: finished WITH WARNINGS (exit code 2), see the log above.")
        return 0
    return code


def main(argv: list[str]) -> int:
    commands = {"ensure-env": ensure_env, "wait-db": wait_db}
    if argv and argv[0] == "job":
        return run_job_for_humans(argv[1:])
    if len(argv) != 1 or argv[0] not in commands:
        print(f"usage: python -m core.devtools {{{'|'.join([*commands, 'job'])}}}", file=sys.stderr)
        return 1
    return commands[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
