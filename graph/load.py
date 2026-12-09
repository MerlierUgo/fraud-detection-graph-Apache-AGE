"""Load the fraud graph from `er.*` and the vault (docs/graph_model.md).

Full rebuild, in the caller's transaction (G1): drop the graph, create it again, then

    labels -> nodes (batched UNWIND ... CREATE) -> vertex indexes + ANALYZE
           -> edges (batched UNWIND ... MATCH ... WHERE ... CREATE) -> edge indexes + ANALYZE

Nothing is visible to readers before the caller commits; a failure rolls back to the
previous graph. Bulk-loading choices are measured, not guessed (docs/age_notes.md):

* edges MATCH their ends with ``WHERE a.key = r.src`` (equality -> hash join). The map form
  ``(a:Person {person_id: r.src})`` is a containment test that needs a GIN index, and falls
  back to a nested loop without one (~80x slower).
* AGE creates no index on label tables: the loader adds them (G6).

Only constant identifiers taken from graph/model.py (validated) are inlined in the Cypher
text; every value travels in the ``$rows`` parameter.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg

from core.db import check_identifier, create_graph, cypher, drop_graph
from core.jobs import JobError
from graph.model import EDGES, NODES, EdgeSpec, NodeSpec, edge_labels, node

BATCH = 2_000

Log = Callable[..., None]


# ------------------------------------------------------------------ source rows
def _jsonable(value: Any) -> Any:
    """agtype has no date / decimal type: dates become ISO strings (comparable as text),
    amounts become floats."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def read_rows(conn: psycopg.Connection, spec: NodeSpec | EdgeSpec) -> tuple[list[str], list[dict]]:
    """Run the spec's SQL file; return (column names, rows as JSON-ready dicts)."""
    cur = conn.execute(spec.path.read_text(encoding="utf-8"))
    cols = [check_identifier(d.name, "property") for d in cur.description]
    rows = [{c: _jsonable(v) for c, v in zip(cols, r, strict=True)} for r in cur.fetchall()]
    return cols, rows


# ------------------------------------------------------------------ Cypher templates
def _props(cols: list[str]) -> str:
    """` {a: r.a, b: r.b}` (leading space), or nothing when there is no property."""
    return " {" + ", ".join(f"{c}: r.{c}" for c in cols) + "}" if cols else ""


def node_query(spec: NodeSpec, cols: list[str]) -> str:
    label = check_identifier(spec.label, "label")
    return f"UNWIND $rows AS r CREATE (n:{label}{_props(cols)}) RETURN count(n)"


def edge_query(spec: EdgeSpec, cols: list[str]) -> str:
    src, dst = node(spec.src), node(spec.dst)
    props = [c for c in cols if c not in ("src", "dst")]
    for name in (spec.label, src.label, src.key, dst.label, dst.key):
        check_identifier(name, "label or key")
    return (
        f"UNWIND $rows AS r "
        f"MATCH (a:{src.label}), (b:{dst.label}) "
        f"WHERE a.{src.key} = r.src AND b.{dst.key} = r.dst "
        f"CREATE (a)-[e:{spec.label}{_props(props)}]->(b) RETURN count(e)"
    )


def _create_batched(conn: psycopg.Connection, graph: str, query: str, rows: list[dict]) -> int:
    created = 0
    for i in range(0, len(rows), BATCH):
        ((n,),) = cypher(conn, query, {"rows": rows[i : i + BATCH]}, graph=graph)
        created += n
    return created


# ------------------------------------------------------------------ indexes (G6)
def _table(graph: str, label: str) -> str:
    return f'"{check_identifier(graph, "graph")}"."{check_identifier(label, "label")}"'


def index_vertex_label(conn: psycopg.Connection, graph: str, spec: NodeSpec) -> None:
    t = _table(graph, spec.label)
    key = check_identifier(spec.key, "key")
    conn.execute(f"CREATE UNIQUE INDEX ON {t} (id)")
    # The uniqueness constraint AGE does not offer: a duplicate key fails the load.
    conn.execute(
        f"CREATE UNIQUE INDEX ON {t} "
        f"(ag_catalog.agtype_access_operator(properties, '\"{key}\"'::agtype))"
    )
    # For scenario queries written with the map form (n:Label {prop: $value}).
    conn.execute(f"CREATE INDEX ON {t} USING gin (properties)")
    conn.execute(f"ANALYZE {t}")


def index_edge_label(conn: psycopg.Connection, graph: str, label: str) -> None:
    t = _table(graph, label)
    conn.execute(f"CREATE UNIQUE INDEX ON {t} (id)")
    conn.execute(f"CREATE INDEX ON {t} (start_id)")
    conn.execute(f"CREATE INDEX ON {t} (end_id)")
    conn.execute(f"ANALYZE {t}")


# ------------------------------------------------------------------ load
def load_nodes(conn: psycopg.Connection, graph: str, spec: NodeSpec, info: Log) -> int:
    cols, rows = read_rows(conn, spec)
    if spec.key not in cols:
        raise JobError(f"{spec.path}: key column {spec.key!r} missing")
    keys = [r[spec.key] for r in rows]
    if None in keys:
        raise JobError(f"{spec.label}: {keys.count(None)} rows without {spec.key}")
    if len(set(keys)) != len(keys):
        raise JobError(f"{spec.label}: {len(keys) - len(set(keys))} duplicate {spec.key}")
    created = _create_batched(conn, graph, node_query(spec, cols), rows)
    index_vertex_label(conn, graph, spec)
    info(f"nodes {spec.label} loaded", label=spec.label, count=created)
    return created


def load_edges(conn: psycopg.Connection, graph: str, spec: EdgeSpec, info: Log, warn: Log) -> int:
    cols, rows = read_rows(conn, spec)
    if cols[:2] != ["src", "dst"]:
        raise JobError(f"{spec.path}: the first two columns must be src, dst")
    complete = [r for r in rows if r["src"] is not None and r["dst"] is not None]
    created = _create_batched(conn, graph, edge_query(spec, cols), complete)
    lost = len(rows) - created
    if lost:
        # An end node is missing: an ER / vault inconsistency, never a silent drop.
        warn(
            f"edges {spec.label} {spec.src}->{spec.dst}: {lost} rows without both end nodes",
            label=spec.label,
            lost=lost,
        )
    info(f"edges {spec.label} {spec.src}->{spec.dst} loaded", label=spec.label, count=created)
    return created


def load_graph(conn: psycopg.Connection, graph: str, info: Log, warn: Log) -> dict[str, Any]:
    """Rebuild `graph` inside the current transaction; return metrics. The caller commits."""
    t0 = time.perf_counter()
    drop_graph(conn, graph)
    create_graph(conn, graph)
    for n in NODES:
        conn.execute("SELECT ag_catalog.create_vlabel(%s, %s)", (graph, n.label))
    for label in edge_labels():
        conn.execute("SELECT ag_catalog.create_elabel(%s, %s)", (graph, label))

    nodes = {n.label: load_nodes(conn, graph, n, info) for n in NODES}
    t_nodes = time.perf_counter()

    edges: dict[str, int] = dict.fromkeys(edge_labels(), 0)
    for e in EDGES:
        edges[e.label] += load_edges(conn, graph, e, info, warn)
    for label in edge_labels():
        index_edge_label(conn, graph, label)

    t_end = time.perf_counter()
    return {
        "graph": graph,
        "nodes": nodes,
        "edges": edges,
        "nodes_s": round(t_nodes - t0, 2),
        "edges_s": round(t_end - t_nodes, 2),
    }
