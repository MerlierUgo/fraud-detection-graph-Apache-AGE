"""Phase 0 smoke test: PostgreSQL 16 + AGE 1.6 up, Cypher round-trip, roles enforced."""

import psycopg
import pytest

from core.config import Role
from core.db import connect, cypher

pytestmark = pytest.mark.db


def test_versions(pipeline_conn):
    server_major, age_version = pipeline_conn.execute(
        "SELECT current_setting('server_version_num')::int / 10000, "
        "(SELECT extversion FROM pg_extension WHERE extname = 'age')"
    ).fetchone()
    assert server_major == 16
    assert age_version == "1.6.0"


def test_cypher_roundtrip(pipeline_conn, tmp_graph):
    cypher(
        pipeline_conn,
        "CREATE (:Person {pid: $pid, name: $name})-[:LIVES_AT]->(:Address {aid: 'a1'})",
        {"pid": "p1", "name": "Émilie Van den Bossche"},
        graph=tmp_graph,
    )
    rows = cypher(
        pipeline_conn,
        "MATCH (p:Person)-[r:LIVES_AT]->(a:Address) RETURN p, type(r), a.aid",
        graph=tmp_graph,
        columns=("p", "rel", "aid"),
    )
    assert len(rows) == 1
    person, rel, aid = rows[0]
    assert person["label"] == "Person"
    assert person["properties"] == {"pid": "p1", "name": "Émilie Van den Bossche"}
    assert (rel, aid) == ("LIVES_AT", "a1")


def test_params_are_not_interpolated(pipeline_conn, tmp_graph):
    """A value full of Cypher/SQL syntax is stored verbatim, not executed."""
    nasty = "x'}) DETACH DELETE n //$$ %s 100%"
    cypher(pipeline_conn, "CREATE (:Person {pid: $pid})", {"pid": nasty}, graph=tmp_graph)
    rows = cypher(pipeline_conn, "MATCH (n:Person) RETURN n.pid", graph=tmp_graph)
    assert rows == [(nasty,)]


def test_pipeline_role_cannot_read_truth(_db_available):
    with connect(Role.PIPELINE) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT 1 FROM truth.anything")


def test_pipeline_role_cannot_load_library(_db_available):
    """Documents why core.db only sets search_path: LOAD is superuser-only."""
    with connect(Role.PIPELINE) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("LOAD 'age'")
