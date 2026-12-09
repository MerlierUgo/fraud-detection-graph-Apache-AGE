"""Job `er_resolve`: entity resolution on top of the vault.

    python -m er [--rebuild]

Always a full recompute (ER is a business rule: same vault + same rules = same result).
--rebuild is accepted so that `make pipeline ARGS=--rebuild` can pass it to every job.
Exit codes: 0 OK, 1 blocking (previous ER result kept), 2 warning (e.g. person rules not
implemented yet: persons are left unmerged).
"""

from __future__ import annotations

import argparse
import sys

from core.config import Role
from core.db import connect
from core.jobs import JobContext, run_job
from er.resolve import run_er

JOB = "er_resolve"


def body(ctx: JobContext) -> None:
    with connect(Role.PIPELINE) as conn:
        ctx.metrics.update(run_er(conn, ctx.info, ctx.warn))
        conn.commit()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m er", description=__doc__.splitlines()[0])
    p.add_argument("--rebuild", action="store_true", help="accepted, ER always recomputes")
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    return run_job(JOB, body, args=vars(args))


if __name__ == "__main__":
    sys.exit(main())
