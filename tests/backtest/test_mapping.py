"""Truth -> graph key mapping (backtest/) and the generated-data check (scripts/)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from backtest.mapping import ENTITY_TYPES, NodeRef, load_key_map
from backtest.truth import load_truth
from core.db import cypher
from graph.model import NODES

KEYS = {n.label: n.key for n in NODES}
PIPELINE_PACKAGES = ("core", "vault", "er", "graph", "scenarios", "scoring")


def test_pipeline_never_imports_the_backtest():
    """backtest/ reads `truth`: no pipeline layer may depend on it."""
    for package in PIPELINE_PACKAGES:
        for path in Path(package).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                assert not any(n.split(".")[0] == "backtest" for n in names), path


@pytest.mark.db
def test_truth_records_carry_scenario_codes(admin_conn):
    records = load_truth(admin_conn)
    assert {r.kind for r in records} == {"fraud", "trap"}
    assert all(r.scenario_code.startswith("SC") for r in records)
    sc03 = load_truth(admin_conn, "SC03")
    assert sc03 and {r.scenario_code for r in sc03} == {"SC03"}


@pytest.mark.db
@pytest.mark.parametrize("etype", ENTITY_TYPES)
def test_mapped_keys_are_graph_nodes(admin_conn, etype):
    """Round trip on a sample: golden id -> graph key -> the node exists, with that key."""
    km = load_key_map(admin_conn)
    sample = sorted(gid for (t, gid) in km.nodes if t == etype)[:25]
    assert sample, f"no {etype} mapped"
    refs: set[NodeRef] = set().union(*(km.of(etype, gid) for gid in sample))
    for label in {r.label for r in refs}:
        keys = [r.key for r in refs if r.label == label]
        rows = cypher(
            admin_conn,
            f"MATCH (n:{label}) WHERE n.{KEYS[label]} IN $keys RETURN count(n)",
            {"keys": keys},
        )
        assert rows == [(len(keys),)], label


@pytest.mark.db
def test_unknown_entity_type_is_an_error(admin_conn):
    km = load_key_map(admin_conn)
    with pytest.raises(KeyError):
        km.of("household", "HH00001")


@pytest.mark.db
def test_every_pattern_and_trap_is_in_the_graph(graph_run, capsys):
    from scripts.check_generated_data import main

    assert main([]) == 0
    assert "exit 0" in capsys.readouterr().out
