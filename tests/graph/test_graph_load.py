"""Graph loading on the dev dataset (needs `make up`; reloads vault, ER and graph).

These tests check that the graph is a faithful copy of its sources (counts, no duplicates,
indexes, rebuild). They deliberately do NOT look for fraud patterns: writing those queries is
phase 5 (scenarios/), the user's part.
"""

from __future__ import annotations

import psycopg
import pytest

from core.config import get_settings
from core.db import cypher
from graph.model import EDGES, NODES, edge_labels

pytestmark = pytest.mark.db

GRAPH = get_settings().graph_name


def sql_count(conn, path) -> int:
    sql = path.read_text(encoding="utf-8")
    return conn.execute(f"SELECT count(*) FROM ({sql}) s").fetchone()[0]


def graph_count(conn, label: str, *, edge: bool) -> int:
    pattern = f"()-[x:{label}]->()" if edge else f"(x:{label})"
    return cypher(conn, f"MATCH {pattern} RETURN count(x)")[0][0]


def test_job_succeeds(graph_run):
    assert graph_run == 0


@pytest.mark.parametrize("spec", NODES, ids=lambda s: s.label)
def test_one_node_per_source_row(conn, spec):
    assert graph_count(conn, spec.label, edge=False) == sql_count(conn, spec.path)


@pytest.mark.parametrize("label", edge_labels())
def test_one_edge_per_source_row(conn, label):
    expected = sum(sql_count(conn, e.path) for e in EDGES if e.label == label)
    assert graph_count(conn, label, edge=True) == expected


@pytest.mark.parametrize("label", edge_labels())
def test_no_duplicate_edge(conn, label):
    (dups,) = conn.execute(
        f'SELECT count(*) FROM (SELECT 1 FROM "{GRAPH}"."{label}" '
        "GROUP BY start_id, end_id, properties::text HAVING count(*) > 1) d"
    ).fetchone()
    assert dups == 0


def test_every_label_table_is_indexed(conn):
    rows = conn.execute(
        "SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = %s", (GRAPH,)
    ).fetchall()
    by_table: dict[str, list[str]] = {}
    for table, ddl in rows:
        by_table.setdefault(table, []).append(ddl)
    for n in NODES:
        ddl = " ".join(by_table[n.label])
        assert f'"{n.key}"\'::agtype' in ddl and "gin (properties)" in ddl, n.label
    for label in edge_labels():
        ddl = " ".join(by_table[label])
        assert "(start_id)" in ddl and "(end_id)" in ddl, label


def test_node_key_is_unique_like_a_constraint(conn):
    """AGE has no uniqueness constraint; the unique expression index plays that role."""
    any_id = cypher(conn, "MATCH (p:Person) RETURN p.person_id LIMIT 1")[0][0]
    conn.autocommit = False
    try:
        with pytest.raises(psycopg.errors.UniqueViolation):
            cypher(conn, "CREATE (:Person {person_id: $id})", {"id": any_id})
    finally:
        conn.rollback()
        conn.autocommit = True


def test_claims_reach_persons_policies_and_vehicles(conn):
    """Navigation sanity: the claim core is connected end to end."""
    ((n,),) = cypher(
        conn,
        "MATCH (:Person)-[:INVOLVED_IN]->(c:Claim)-[:ON_POLICY]->(:Policy)<-[:HOLDS]-(:Person) "
        "RETURN count(DISTINCT c)",
    )
    assert n > 0.9 * graph_count(conn, "Claim", edge=False)


def test_property_types(conn):
    """agtype has no date: dates are ISO strings (text order = time order), amounts floats."""
    ((c,),) = cypher(conn, "MATCH (c:Claim) WHERE c.amount_claimed > 0 RETURN c LIMIT 1")
    props = c["properties"]
    assert isinstance(props["amount_claimed"], float)
    assert len(props["occurrence_date"]) == 10 and props["occurrence_date"][4] == "-"


def test_rebuild_is_idempotent(conn, graph_run):
    from graph.__main__ import main

    before = {lab: graph_count(conn, lab, edge=True) for lab in edge_labels()}
    before |= {n.label: graph_count(conn, n.label, edge=False) for n in NODES}
    assert main([]) == 0
    after = {lab: graph_count(conn, lab, edge=True) for lab in edge_labels()}
    after |= {n.label: graph_count(conn, n.label, edge=False) for n in NODES}
    assert after == before
