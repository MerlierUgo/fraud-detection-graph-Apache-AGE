"""Job `vault_load`: staging -> raw vault -> business vault.

    python -m vault [--rebuild]

Exit codes: 0 OK, 1 blocking (nothing or partial batches loaded, safe to rerun),
2 warning (loaded, but data-quality checks found something to look at).
"""

from __future__ import annotations

import argparse
import sys

import psycopg

from core.config import Role
from core.db import connect
from core.jobs import JobContext, JobError, run_job
from vault.business import refresh_business_vault
from vault.loader import BIZ_DDL, OPS_DDL, RAW_DDL, apply_ddl, load_raw_vault
from vault.model import expected_tables

JOB = "vault_load"

# Data-quality checks: (description, query returning a count). > 0 => warning (exit 2).
DQ_CHECKS = [
    (
        "policy holders referenced by POLICY_ADMIN without any party record",
        """SELECT count(*) FROM raw_vault.link_policy_holder l
           WHERE NOT EXISTS (SELECT 1 FROM raw_vault.sat_party_pa s
                             WHERE s.party_hk = l.party_hk)""",
    ),
    (
        "claims on policies unknown to POLICY_ADMIN",
        """SELECT count(*) FROM raw_vault.link_claim_policy l
           WHERE NOT EXISTS (SELECT 1 FROM raw_vault.sat_policy_pa s
                             WHERE s.policy_hk = l.policy_hk)""",
    ),
    (
        "claims without any FRISS score",
        """SELECT count(*) FROM raw_vault.hub_claim h
           WHERE NOT EXISTS (SELECT 1 FROM raw_vault.sat_claim_friss f
                             WHERE f.claim_hk = h.claim_hk)""",
    ),
]


def drop_vault(conn: psycopg.Connection) -> None:
    """Drop every raw / business vault object (the pipeline role owns them)."""
    rows = conn.execute(
        "SELECT 'VIEW', schemaname, viewname FROM pg_views WHERE schemaname = 'biz_vault' "
        "UNION ALL SELECT 'TABLE', schemaname, tablename FROM pg_tables "
        "WHERE schemaname IN ('raw_vault', 'biz_vault')"
    ).fetchall()
    for kind, schema, name in rows:
        conn.execute(f'DROP {kind} IF EXISTS "{schema}"."{name}" CASCADE')
    conn.execute("DELETE FROM ops.vault_source")
    conn.execute("DELETE FROM ops.vault_batches")


def check_columns(conn: psycopg.Connection) -> None:
    rows = conn.execute(
        "SELECT table_name, array_agg(column_name::text ORDER BY ordinal_position) "
        "FROM information_schema.columns WHERE table_schema = 'raw_vault' GROUP BY 1"
    ).fetchall()
    actual = dict(rows)
    for table, cols in expected_tables().items():
        if actual.get(table) != cols:
            raise JobError(
                f"raw_vault.{table}: DDL columns {actual.get(table)} != model {cols}. "
                "Fix sql/raw_vault or vault/model.py (then --rebuild if the table changed)."
            )


def body(ctx: JobContext, rebuild: bool) -> None:
    with connect(Role.PIPELINE) as conn:
        try:
            control = conn.execute(
                "SELECT dataset_sha256, seed, n_claims FROM stg.load_control "
                "ORDER BY loaded_at DESC LIMIT 1"
            ).fetchone()
        except psycopg.errors.UndefinedTable:
            control = None
        if control is None:
            raise JobError("stg has no load_control row: run `make seed` first")
        conn.rollback()
        sha, seed, n_claims = control
        ctx.info("staging dataset", dataset_sha256=sha[:16], seed=seed, n_claims=n_claims)

        known = [r[0] for r in conn.execute("SELECT dataset_sha256 FROM ops.vault_source")]
        if rebuild:
            ctx.info("rebuild requested: dropping raw and business vault")
            drop_vault(conn)
        elif known and sha not in known:
            raise JobError(
                "stg holds another synthetic world than the one in the raw vault "
                f"(stg {sha[:16]}, vault {known[0][:16]}). The vault is insert-only: rerun "
                "with `make pipeline ARGS=--rebuild` to rebuild it from scratch."
            )
        apply_ddl(conn, RAW_DDL, BIZ_DDL)
        check_columns(conn)
        conn.execute(
            "INSERT INTO ops.vault_source (dataset_sha256, seed, n_claims, first_run_id) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (sha, seed, n_claims, ctx.run_id),
        )
        conn.commit()

        result = load_raw_vault(conn, ctx.run_id, log=ctx.info)
        ctx.metrics["batches"] = result.batches
        ctx.metrics["inserted"] = result.inserted
        ctx.info("raw vault loaded", batches=result.batches,
                 rows=sum(result.inserted.values()))  # fmt: skip

        ctx.metrics["business_vault"] = refresh_business_vault(conn)
        ctx.info("business vault refreshed", tables=ctx.metrics["business_vault"])

        for label, query in DQ_CHECKS:
            (n,) = conn.execute(query).fetchone()
            if n:
                ctx.warn(f"data quality: {n} {label}", check=label, count=n)
        conn.commit()


def bootstrap() -> None:
    with connect(Role.PIPELINE) as conn:
        apply_ddl(conn, OPS_DDL)
        conn.commit()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m vault", description=__doc__.splitlines()[0])
    p.add_argument(
        "--rebuild", action="store_true", help="drop and rebuild the vault from stg (new world)"
    )
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    return run_job(JOB, lambda ctx: body(ctx, args.rebuild), args=vars(args), bootstrap=bootstrap)


if __name__ == "__main__":
    sys.exit(main())
