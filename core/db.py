"""Database connections and Apache AGE helpers.

Facts verified against `apache/age:release_PG16_1.6.0` (see docs/age_notes.md):

* AGE is preloaded by the server (`shared_preload_libraries=age`). A non-superuser
  role cannot run `LOAD 'age'` (and does not need to): it only needs
  `SET search_path = ag_catalog, "$user", public`.
* The Cypher text must be a dollar-quoted *constant* inside the SQL, so it is
  inlined; it can never carry user values. Values go through the 3rd argument of
  `cypher()`, an agtype map bound as a regular query parameter (`$name` in Cypher).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import psycopg

from core.agtype import parse_agtype
from core.config import Role, get_settings

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def check_identifier(name: str, what: str) -> str:
    """Validate a SQL / Cypher identifier (graph, label, property, column) before inlining it."""
    if not _IDENTIFIER.match(name):
        raise ValueError(f"Invalid {what} name: {name!r}")
    return name


def connect(role: Role = Role.PIPELINE, *, autocommit: bool = False) -> psycopg.Connection:
    """Open a plain PostgreSQL connection with the given role."""
    return psycopg.connect(
        **get_settings().conninfo(role),
        autocommit=autocommit,
        application_name=f"fraud-poc-{role.value}",
    )


def prepare_age(conn: psycopg.Connection) -> None:
    """Make AGE functions and the `agtype` type resolvable in this session."""
    conn.execute('SET search_path = ag_catalog, "$user", public')
    if not conn.autocommit:
        conn.commit()  # a SET inside a rolled-back transaction would be lost


@contextmanager
def age_session(
    role: Role = Role.PIPELINE, *, autocommit: bool = False
) -> Iterator[psycopg.Connection]:
    """Connection ready for `cypher()` calls. Commits on success, rolls back on error."""
    with connect(role, autocommit=autocommit) as conn:
        prepare_age(conn)
        yield conn


def cypher(
    conn: psycopg.Connection,
    query: str,
    params: Mapping[str, Any] | None = None,
    *,
    graph: str | None = None,
    columns: Sequence[str] = ("v",),
    parse: bool = True,
) -> list[tuple[Any, ...]]:
    """Run an openCypher query through AGE and return its rows.

    Args:
        query: Cypher text. Reference values as ``$name``, never format them in.
        params: values for the ``$name`` placeholders (JSON-serialisable).
        graph: graph name, defaults to ``GRAPH_NAME`` from settings.
        columns: names of the returned columns; must match the RETURN arity.
        parse: convert agtype text to Python objects (see ``core.agtype``).
    """
    graph = check_identifier(graph or get_settings().graph_name, "graph")
    cols = ", ".join(f"{check_identifier(c, 'column')} agtype" for c in columns)
    if "$$" in query:
        raise ValueError("Cypher query must not contain '$$' (it is dollar-quoted).")

    if params is None:
        sql = f"SELECT * FROM cypher('{graph}', $${query}$$) AS ({cols})"
        rows = conn.execute(sql).fetchall()
    else:
        # psycopg treats '%' as a placeholder marker when args are given: escape the
        # Cypher text (modulo operator, LIKE-style patterns) before adding our %s.
        escaped = query.replace("%", "%%")
        sql = f"SELECT * FROM cypher('{graph}', $${escaped}$$, %s) AS ({cols})"
        rows = conn.execute(sql, (json.dumps(params, default=str),)).fetchall()

    if not parse:
        return rows
    return [tuple(parse_agtype(v) for v in row) for row in rows]


def graph_exists(conn: psycopg.Connection, graph: str) -> bool:
    row = conn.execute("SELECT 1 FROM ag_catalog.ag_graph WHERE name = %s", (graph,)).fetchone()
    return row is not None


def create_graph(conn: psycopg.Connection, graph: str, *, if_not_exists: bool = True) -> None:
    graph = check_identifier(graph, "graph")
    if if_not_exists and graph_exists(conn, graph):
        return
    conn.execute("SELECT ag_catalog.create_graph(%s)", (graph,))


def drop_graph(conn: psycopg.Connection, graph: str, *, if_exists: bool = True) -> None:
    graph = check_identifier(graph, "graph")
    if if_exists and not graph_exists(conn, graph):
        return
    conn.execute("SELECT ag_catalog.drop_graph(%s, true)", (graph,))
