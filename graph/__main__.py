"""Job `graph_load`: build the AGE fraud graph from entity resolution and the vault.

    python -m graph [--rebuild]

Always a full rebuild in one transaction (docs/graph_model.md, G1): ER ids change when
clusters merge, so an incremental graph would drift. --rebuild is accepted so that
`make pipeline ARGS=--rebuild` can pass it to every job.
Exit codes: 0 OK, 1 blocking (previous graph kept), 2 warning (loaded, but some edges lost
an end node: see the log).
"""

from __future__ import annotations

import argparse
import sys

from core.config import Role, get_settings
from core.db import age_session, connect
from core.jobs import JobContext, JobError, run_job
from graph.load import load_graph
from vault.loader import OPS_DDL, apply_ddl

JOB = "graph_load"


def check_preconditions(conn) -> None:
    ready = conn.execute("SELECT to_regclass('er.person_xref') IS NOT NULL").fetchone()[0]
    if ready:
        ready = conn.execute("SELECT EXISTS (SELECT 1 FROM er.person_xref)").fetchone()[0]
    if not ready:
        raise JobError("entity resolution has not run: `make er` (or `make pipeline`) first")


def body(ctx: JobContext) -> None:
    graph = get_settings().graph_name
    with age_session(Role.PIPELINE) as conn:
        check_preconditions(conn)
        ctx.metrics.update(load_graph(conn, graph, ctx.info, ctx.warn))
        conn.commit()
    ctx.info("graph committed", graph=graph)


def bootstrap() -> None:
    with connect(Role.PIPELINE) as conn:
        apply_ddl(conn, OPS_DDL)
        conn.commit()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m graph", description=__doc__.splitlines()[0])
    p.add_argument("--rebuild", action="store_true", help="accepted, the graph is always rebuilt")
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    return run_job(JOB, body, args=vars(args), bootstrap=bootstrap)


if __name__ == "__main__":
    sys.exit(main())
