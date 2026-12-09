"""Generic staging -> raw vault loader, driven by vault.model.

Each batch (one extract date) is loaded in the Data Vault order: hubs, then links, then
satellites, in one transaction. Batches are replayed in chronological order, which is what
monthly production runs would have done one month at a time.

Idempotent by construction:
* hubs / links: INSERT ... ON CONFLICT DO NOTHING on the hash key;
* satellites: a row is inserted only if its hash_diff differs from the latest row of the
  same key at that date, and (key, load_dts) is the primary key.
Running the loader twice on the same staging data inserts nothing the second time.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import psycopg

from vault.model import HUBS, SOURCES, Hub, Key, Link, Sat, Source, sat_parent_column

RAW_DDL = Path("sql/raw_vault")
BIZ_DDL = Path("sql/business_vault")
OPS_DDL = Path("sql/ops")

SEP = "'||'"  # separator between key parts / attributes inside a hash


# ------------------------------------------------------------------ hash expressions


def bk_expr(hub: Hub, key: Key) -> str:
    """Normalised business key value (NULL when the source row has no key)."""
    raw = f"({key.column})"
    if hub.normalise == "bce":
        # format unification only: keep the digits, restore the leading 0 of old numbers
        return f"lpad(NULLIF(regexp_replace({raw}, '[^0-9]', '', 'g'), ''), 10, '0')"
    return f"NULLIF(upper(trim({raw})), '')"


def key_string(hub: Hub, key: Key) -> str:
    """String that is hashed into the hub hash key: '[DOMAIN||]NORMALISED_KEY'."""
    bk = bk_expr(hub, key)
    return f"('{key.domain}' || {SEP} || {bk})" if hub.collision_code else bk


def hub_hk(src: Source, alias: str) -> str:
    key = src.keys[alias]
    # cast: md5() returns text; comparing text to the char(32) columns would disable indexes
    return f"md5({key_string(HUBS[key.hub], key)})::char(32)"


def link_hk(src: Source, link: Link) -> str:
    """Link hash = MD5 of the business keys of its hubs (+ dependent child keys), in order."""
    parts = [key_string(HUBS[src.keys[alias].hub], src.keys[alias]) for _, alias in link.hubs]
    parts += [f"coalesce(upper(trim({c}::text)), '')" for c in link.dependent_keys]
    return f"md5({f' || {SEP} || '.join(parts)})::char(32)"


def link_present(src: Source, link: Link) -> str:
    """All hub keys of the link are present (no zero keys: see docs/data_vault.md)."""
    return " AND ".join(f"{hub_hk(src, alias)} IS NOT NULL" for _, alias in link.hubs)


def hash_diff(columns: tuple[str, ...]) -> str:
    parts = [f"coalesce(trim({c}::text), '')" for c in columns]
    return f"md5({f' || {SEP} || '.join(parts)})::char(32)"


# ------------------------------------------------------------------- SQL statements


def _where(src: Source, extra: str) -> str:
    cond = [f"{src.date_column} = %(d)s", extra]
    if src.where:
        cond.append(f"({src.where})")
    return " AND ".join(cond)


def hub_sql(src: Source, alias: str) -> tuple[str, str]:
    key = src.keys[alias]
    hub = HUBS[key.hub]
    bk_cols = ", ".join(hub.bk_columns)
    values = [f"{bk_expr(hub, key)} AS {hub.bk_columns[-1]}"]
    if hub.collision_code:
        values.insert(0, f"'{key.domain}' AS {hub.bk_columns[0]}")
    hk = hub_hk(src, alias)
    sql = f"""
        INSERT INTO raw_vault.{hub.table} ({hub.hk}, {bk_cols}, load_dts, record_source)
        SELECT DISTINCT ON (hk) hk, {bk_cols}, %(d)s::timestamp, record_source
        FROM (SELECT {hk} AS hk, {", ".join(values)}, record_source
              FROM {src.table} WHERE {_where(src, f"{hk} IS NOT NULL")}) s
        ORDER BY hk, record_source
        ON CONFLICT ({hub.hk}) DO NOTHING"""
    return hub.table, sql


def link_sql(src: Source, link: Link) -> tuple[str, str]:
    hk_cols = [f"{col}_hk" for col, _ in link.hubs]
    hk_vals = [f"{hub_hk(src, alias)} AS {col}_hk" for col, alias in link.hubs]
    dck_vals = [f"trim({c}::text) AS {c}" for c in link.dependent_keys]
    cols = [f"{link.name}_hk", *hk_cols, *link.dependent_keys]
    sql = f"""
        INSERT INTO raw_vault.{link.table} ({", ".join(cols)}, load_dts, record_source)
        SELECT DISTINCT ON (lhk) {", ".join(["lhk", *hk_cols, *link.dependent_keys])},
               %(d)s::timestamp, record_source
        FROM (SELECT {", ".join([f"{link_hk(src, link)} AS lhk", *hk_vals, *dck_vals])},
                     record_source
              FROM {src.table} WHERE {_where(src, link_present(src, link))}) s
        ORDER BY lhk, record_source
        ON CONFLICT ({link.name}_hk) DO NOTHING"""
    return link.table, sql


def sat_sql(src: Source, sat: Sat) -> tuple[str, str]:
    kind, name = src.parent_of(sat)
    if kind == "hub":
        parent_hk, present = hub_hk(src, name), f"{hub_hk(src, name)} IS NOT NULL"
    else:
        link = next(lk for lk in src.links if lk.name == name)
        parent_hk, present = link_hk(src, link), link_present(src, link)
    pcol = sat_parent_column(src, sat)
    cols = ", ".join(sat.columns)
    sql = f"""
        INSERT INTO raw_vault.{sat.table} ({pcol}, load_dts, record_source, hash_diff, {cols})
        SELECT s.hk, %(d)s::timestamp, s.record_source, s.hd, {", ".join(f"s.{c}" for c in sat.columns)}
        FROM (SELECT DISTINCT ON (hk) *
              FROM (SELECT {parent_hk} AS hk, {hash_diff(sat.columns)} AS hd, record_source, {cols}
                    FROM {src.table} WHERE {_where(src, present)}) x
              ORDER BY hk, hd) s
        LEFT JOIN LATERAL (
            SELECT t.hash_diff FROM raw_vault.{sat.table} t
            WHERE t.{pcol} = s.hk AND t.load_dts <= %(d)s::timestamp
            ORDER BY t.load_dts DESC LIMIT 1) prev ON true
        WHERE prev.hash_diff IS DISTINCT FROM s.hd
        ON CONFLICT ({pcol}, load_dts) DO NOTHING"""  # noqa: E501
    return sat.table, sql


def batch_statements(src: Source) -> list[tuple[str, str]]:
    """All statements of one source for one batch, in hub -> link -> satellite order."""
    stmts = [hub_sql(src, alias) for alias in src.keys]
    stmts += [link_sql(src, lk) for lk in src.links]
    stmts += [sat_sql(src, s) for s in src.sats]
    return stmts


# ------------------------------------------------------------------------- loading


@dataclass
class LoadResult:
    batches: int
    inserted: dict[str, int]


def apply_ddl(conn: psycopg.Connection, *dirs: Path) -> None:
    for d in dirs:
        for f in sorted(d.glob("*.sql")):
            conn.execute(f.read_text(encoding="utf-8"))


def source_dates(conn: psycopg.Connection, *, skip_loaded: bool) -> dict[date, list[Source]]:
    """Batches to load: (date -> sources), oldest first. With `skip_loaded`, batches already
    registered in ops.vault_batches are left out (incremental run)."""
    done: set[tuple[str, date]] = set()
    if skip_loaded:
        done = set(conn.execute("SELECT source_table, batch_date FROM ops.vault_batches"))
    by_date: dict[date, list[Source]] = defaultdict(list)
    for src in SOURCES:
        rows = conn.execute(f"SELECT DISTINCT {src.date_column} FROM {src.table}").fetchall()
        for (d,) in rows:
            if (src.table, d) not in done:
                by_date[d].append(src)
    return dict(sorted(by_date.items()))


def load_raw_vault(
    conn: psycopg.Connection, run_id=None, *, skip_loaded: bool = True, log=None
) -> LoadResult:
    """Replay the staging batches in date order, hubs -> links -> satellites.

    One transaction per batch date, registered in ops.vault_batches when `run_id` is given:
    a crash leaves whole batches only. With skip_loaded=False every batch is replayed: the
    SQL itself is idempotent, so this inserts nothing new (that is what the tests check).
    """
    # hash_diff hashes dates / numbers as text: pin their text format so the hashes do not
    # depend on the session settings of whoever runs the loader
    conn.execute("SET datestyle = 'ISO, YMD'")
    conn.execute("SET extra_float_digits = 1")
    inserted: dict[str, int] = {t: 0 for src in SOURCES for t, _ in batch_statements(src)}
    plans = {src.table: batch_statements(src) for src in SOURCES}
    batches = source_dates(conn, skip_loaded=skip_loaded)
    for i, (d, sources) in enumerate(batches.items(), 1):
        try:
            for src in sources:
                for table, sql in plans[src.table]:
                    inserted[table] += conn.execute(sql, {"d": d}).rowcount
                if run_id is not None:
                    conn.execute(
                        "INSERT INTO ops.vault_batches (source_table, batch_date, run_id) "
                        "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                        (src.table, d, run_id),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        if log is not None and (d + timedelta(days=1)).day == 1 and d.month % 6 == 0:
            log(f"batch {d} loaded", batch=i, of=len(batches))
    return LoadResult(len(batches), dict(sorted(inserted.items())))
