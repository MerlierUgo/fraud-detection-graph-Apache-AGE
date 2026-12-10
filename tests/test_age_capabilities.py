"""Executable documentation of what openCypher-on-AGE 1.6.0 supports.

If the AGE image is upgraded, a failing test here tells you exactly which
assumption of docs/age_notes.md changed. Keep the two in sync.
"""

import json
import uuid

import psycopg
import pytest

from core.db import create_graph, cypher, drop_graph, graph_exists

pytestmark = pytest.mark.db


def _seed(conn, graph):
    cypher(
        conn,
        "CREATE (:Person {pid: 'p1'})-[:KNOWS]->(:Person {pid: 'p2'})"
        "-[:KNOWS]->(:Person {pid: 'p3'})",
        graph=graph,
    )


SUPPORTED = {
    "merge_plain": "MERGE (n:Person {pid: 'p1'}) RETURN n",
    "var_length_path": "MATCH p = (:Person {pid: 'p1'})-[*1..3]-(:Person {pid: 'p3'}) RETURN p",
    "optional_match": "MATCH (n:Person {pid: 'p1'}) OPTIONAL MATCH (n)-[:NOPE]->(m) RETURN m",
    "exists_pattern": "MATCH (n:Person) WHERE EXISTS((n)-[:KNOWS]->()) RETURN n.pid",
    "list_comprehension": "RETURN [x IN range(1, 5) WHERE x % 2 = 0 | x * 10]",
    "collect_size": "MATCH (n:Person) RETURN size(collect(n.pid))",
}

UNSUPPORTED = {
    "merge_on_create_set": "MERGE (n:Person {pid: 'm1'}) ON CREATE SET n.created = true RETURN n",
    "merge_on_match_set": "MERGE (n:Person {pid: 'p1'}) ON MATCH SET n.seen = true RETURN n",
    "shortest_path": (
        "MATCH p = shortestPath((:Person {pid: 'p1'})-[*]-(:Person {pid: 'p3'})) RETURN p"
    ),
    "foreach": "MATCH (n:Person {pid: 'p1'}) FOREACH (x IN [1, 2] | SET n.f = x) RETURN n",
    "call_subquery": "CALL { MATCH (n:Person) RETURN count(n) AS c } RETURN c",
    "multi_label": "CREATE (n:Person:Company {pid: 'x'}) RETURN n",
}


@pytest.mark.parametrize("name", SUPPORTED)
def test_supported(pipeline_conn, tmp_graph, name):
    _seed(pipeline_conn, tmp_graph)
    assert cypher(pipeline_conn, SUPPORTED[name], graph=tmp_graph) is not None


@pytest.mark.parametrize("name", UNSUPPORTED)
def test_unsupported(pipeline_conn, tmp_graph, name):
    _seed(pipeline_conn, tmp_graph)
    with pytest.raises(psycopg.errors.SyntaxError):
        cypher(pipeline_conn, UNSUPPORTED[name], graph=tmp_graph)


def test_no_temporal_functions(pipeline_conn, tmp_graph):
    """No date() / duration in AGE 1.6: the graph stores ISO date strings (comparable as
    text); day differences are computed outside Cypher (docs/graph_model.md, G5)."""
    with pytest.raises(psycopg.errors.UndefinedFunction):
        cypher(pipeline_conn, "RETURN date('2025-03-01')", graph=tmp_graph)


def test_order_by_alias_of_aggregate_needs_with(pipeline_conn, tmp_graph):
    """`RETURN x, count(*) AS total ORDER BY total` fails in AGE 1.6 ("could not find rte
    for total"); ordering by the expression, or aggregating in a WITH first, works."""
    _seed(pipeline_conn, tmp_graph)
    with pytest.raises(psycopg.errors.UndefinedColumn, match="could not find rte"):
        cypher(
            pipeline_conn,
            "MATCH (a:Person)-[:KNOWS]->(b) RETURN a.pid, count(b) AS total ORDER BY total DESC",
            graph=tmp_graph,
            columns=("pid", "total"),
        )
    for query in (
        "MATCH (a:Person)-[:KNOWS]->(b) RETURN a.pid, count(b) AS total ORDER BY count(b) DESC",
        "MATCH (a:Person)-[:KNOWS]->(b) WITH a, count(b) AS total "
        "RETURN a.pid, total ORDER BY total DESC",
    ):
        rows = cypher(pipeline_conn, query, graph=tmp_graph, columns=("pid", "total"))
        assert sorted(rows) == [("p1", 1), ("p2", 1)]


def test_unwind_batch_insert(pipeline_conn, tmp_graph):
    """The bulk-load building block for phase 4: one round-trip per batch, not per node."""
    rows = [{"pid": f"b{i}", "name": f"n{i}"} for i in range(500)]
    (count,) = cypher(
        pipeline_conn,
        "UNWIND $rows AS r CREATE (n:Person {pid: r.pid, name: r.name}) RETURN count(n)",
        {"rows": rows},
        graph=tmp_graph,
    )[0]
    assert count == 500


def test_bulk_file_loaders_exist(pipeline_conn):
    names = {
        r[0]
        for r in pipeline_conn.execute(
            "SELECT proname FROM pg_proc WHERE proname LIKE 'load\\_%\\_from\\_file'"
        ).fetchall()
    }
    assert names == {"load_labels_from_file", "load_edges_from_file"}


def test_label_tables_have_no_index_by_default(pipeline_conn, tmp_graph):
    """Only the parent tables `_ag_label_vertex/_edge` get a pkey: a label table such as
    "Person" or "KNOWS" has no index at all, not even on id / start_id / end_id. The graph
    loader creates them (docs/graph_model.md), otherwise every traversal is a seq scan."""
    _seed(pipeline_conn, tmp_graph)
    rows = pipeline_conn.execute(
        "SELECT tablename FROM pg_indexes WHERE schemaname = %s", (tmp_graph,)
    ).fetchall()
    assert {r[0] for r in rows} == {"_ag_label_vertex", "_ag_label_edge"}


def _explain(conn, graph, query, params):
    escaped = query.replace("%", "%%")
    sql = f"EXPLAIN SELECT * FROM cypher('{graph}', $${escaped}$$, %s) AS (v agtype)"
    return "\n".join(r[0] for r in conn.execute(sql, (json.dumps(params),)).fetchall())


def test_match_map_form_is_containment_where_form_is_equality(pipeline_conn, tmp_graph):
    """Measured in docs/age_notes.md: `{pid: r.pid}` becomes `properties @> {...}` (needs a GIN
    index, otherwise a nested loop: ~80x slower in bulk), `WHERE n.pid = r.pid` becomes an
    equality on `agtype_access_operator` (hash join, no index needed). The loader uses WHERE."""
    _seed(pipeline_conn, tmp_graph)
    params = {"rows": [{"pid": "p1"}]}
    as_map = _explain(
        pipeline_conn, tmp_graph, "UNWIND $rows AS r MATCH (n:Person {pid: r.pid}) RETURN n", params
    )
    as_where = _explain(
        pipeline_conn,
        tmp_graph,
        "UNWIND $rows AS r MATCH (n:Person) WHERE n.pid = r.pid RETURN n",
        params,
    )
    assert "properties @>" in as_map
    assert "@>" not in as_where
    assert "agtype_access_operator(VARIADIC ARRAY[n.properties" in as_where


def test_graph_rebuild_in_one_transaction_is_atomic(pipeline_conn):
    """drop_graph + create_graph + load in ONE transaction: a rollback leaves the previous graph
    untouched, a commit swaps it; repeated twice on the same connection (AGE caches labels per
    backend). This is how `graph_load` rebuilds the graph (docs/graph_model.md, G1)."""
    graph = f"test_{uuid.uuid4().hex[:10]}"
    create_graph(pipeline_conn, graph)
    try:
        cypher(pipeline_conn, "CREATE (:Person {pid: 'old'})", graph=graph)
        pipeline_conn.autocommit = False
        for outcome in ("rollback", "commit", "commit"):
            drop_graph(pipeline_conn, graph)
            create_graph(pipeline_conn, graph)
            cypher(pipeline_conn, "CREATE (:Person {pid: $v})", {"v": outcome}, graph=graph)
            getattr(pipeline_conn, outcome)()
            ((pids,),) = cypher(
                pipeline_conn, "MATCH (n:Person) RETURN collect(n.pid)", graph=graph
            )
            pipeline_conn.commit()
            assert pids == (["old"] if outcome == "rollback" else ["commit"])
    finally:
        pipeline_conn.rollback()
        pipeline_conn.autocommit = True
        if graph_exists(pipeline_conn, graph):
            drop_graph(pipeline_conn, graph)


def test_label_is_a_table_and_can_be_indexed(pipeline_conn, tmp_graph):
    """Each label is a PostgreSQL table in the graph's schema; indexes are expression indexes."""
    _seed(pipeline_conn, tmp_graph)
    pipeline_conn.execute(
        f'CREATE INDEX ON "{tmp_graph}"."Person" '
        "(ag_catalog.agtype_access_operator(properties, '\"pid\"'::agtype))"
    )
    (n,) = pipeline_conn.execute(
        "SELECT count(*) FROM pg_indexes WHERE schemaname = %s AND tablename = 'Person'",
        (tmp_graph,),
    ).fetchone()
    assert n >= 1
