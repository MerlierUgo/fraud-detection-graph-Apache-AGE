"""Load generated tables into PostgreSQL (schemas stg / ext / truth) with the `datagen` role.

Idempotent: the DDL files drop and recreate their tables, then each table is filled with
COPY (fast bulk load). Running `make seed` twice leaves exactly one copy of the data.
The loader refuses to load a DataFrame whose columns differ from the DDL: the SQL files
are the contract that the Data Vault (phase 2) will read.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from psycopg import sql

from core.config import Role
from core.db import connect

DDL_DIRS = [Path("sql/stg"), Path("sql/ext"), Path("sql/truth")]


class SchemaMismatchError(RuntimeError):
    pass


def apply_ddl(conn) -> None:
    for d in DDL_DIRS:
        for f in sorted(d.glob("*.sql")):
            conn.execute(f.read_text(encoding="utf-8"))


def table_columns(conn, name: str) -> list[str]:
    schema, table = name.split(".")
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
        (schema, table),
    ).fetchall()
    return [r[0] for r in rows]


def _python_rows(df: pd.DataFrame):
    clean = df.astype(object).where(df.notna(), None)  # numpy scalars -> Python, NaN -> NULL
    return clean.itertuples(index=False, name=None)


def load_tables(tables: dict[str, pd.DataFrame], control: dict) -> dict[str, int]:
    """Load every table; `control` (dataset_sha256, seed, n_claims, fraud_rate) goes to
    stg.load_control so downstream layers can tell which world is in stg."""
    counts = {}
    with connect(Role.DATAGEN) as conn:
        apply_ddl(conn)
        for name, df in tables.items():
            db_cols = table_columns(conn, name)
            if db_cols != list(df.columns):
                raise SchemaMismatchError(
                    f"{name}: DDL columns {db_cols} != generated {list(df.columns)}"
                )
            schema, table = name.split(".")
            stmt = sql.SQL("COPY {}.{} ({}) FROM STDIN").format(
                sql.Identifier(schema),
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, df.columns)),
            )
            with conn.cursor().copy(stmt) as copy:
                for row in _python_rows(df):
                    copy.write_row(row)
            counts[name] = len(df)
        conn.execute(
            "INSERT INTO stg.load_control (dataset_sha256, seed, n_claims, fraud_rate) "
            "VALUES (%(dataset_sha256)s, %(seed)s, %(n_claims)s, %(fraud_rate)s)",
            control,
        )
        conn.commit()
    return counts
