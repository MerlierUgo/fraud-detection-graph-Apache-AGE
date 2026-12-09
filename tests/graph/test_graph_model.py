"""Static checks of the graph model (no database)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from core.db import check_identifier
from graph.load import edge_query, node_query
from graph.model import EDGES, NODES, EdgeSpec, NodeSpec, edge_labels


def test_identifiers_are_valid_and_labels_unique():
    for n in NODES:
        check_identifier(n.label, "label")
        check_identifier(n.key, "key")
    for e in EDGES:
        check_identifier(e.label, "label")
    labels = [n.label for n in NODES]
    assert len(labels) == len(set(labels))
    assert not set(labels) & set(edge_labels()), "a label cannot be both vertex and edge"


def test_edges_reference_declared_nodes_once_per_pair():
    labels = {n.label for n in NODES}
    for e in EDGES:
        assert e.src in labels and e.dst in labels, e
    triples = [(e.label, e.src, e.dst) for e in EDGES]
    assert len(triples) == len(set(triples))


def test_sql_files_exist_and_never_read_truth():
    for spec in (*NODES, *EDGES):
        assert spec.path.is_file(), spec.path
        sql = spec.path.read_text(encoding="utf-8")
        assert not re.search(r"\btruth\s*\.", sql, re.IGNORECASE), spec.path
    used = {s.path for s in (*NODES, *EDGES)}
    assert set(Path("sql/graph").rglob("*.sql")) == used, "orphan SQL file in sql/graph"


def test_graph_code_never_imports_the_generator():
    """data_gen knows the truth: the graph must be built from what the pipeline found."""
    for path in Path("graph").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] == "data_gen" for n in names), path


def test_templates_carry_no_value_and_match_with_where():
    q = node_query(NodeSpec("Person", "person_id", "x.sql"), ["person_id", "last_name"])
    assert q == (
        "UNWIND $rows AS r CREATE (n:Person {person_id: r.person_id, last_name: r.last_name}) "
        "RETURN count(n)"
    )
    q = edge_query(EdgeSpec("INVOLVED_IN", "Person", "Claim", "x.sql"), ["src", "dst", "role"])
    # WHERE form, not (a:Person {person_id: r.src}): see docs/age_notes.md (bulk loading).
    assert "WHERE a.person_id = r.src AND b.claim_number = r.dst" in q
    assert "CREATE (a)-[e:INVOLVED_IN {role: r.role}]->(b)" in q
    q = edge_query(EdgeSpec("ON_POLICY", "Claim", "Policy", "x.sql"), ["src", "dst"])
    assert "CREATE (a)-[e:ON_POLICY]->(b)" in q
