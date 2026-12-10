"""The scenario contract (scenarios/base.py) and the evaluation harness, before any scenario.

The real scenario tests (test_scNN_*.py) arrive lot by lot with their stubs; here fake
scenarios check that the harness counts found / missed patterns and trap hits correctly.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtest.mapping import KeyMap, NodeRef, load_key_map
from backtest.scenario_eval import evaluate, record_nodes
from backtest.truth import TruthRecord, load_truth
from scenarios.base import Hit
from tests.scenarios.conftest import run_or_xfail


def _rec(kind, pid, persons=(), claims=(), code="SC02"):
    return TruthRecord(kind, code, pid, "X", "", {"person": list(persons)}, list(claims))


def _hit(key, label="Person", code="SC02"):
    return Hit(label, key, code, "because")


KM = KeyMap(
    {
        ("person", "G1"): frozenset({NodeRef("Person", "p1")}),
        ("person", "G2"): frozenset({NodeRef("Person", "p2"), NodeRef("Person", "p2bis")}),
        ("person", "G3"): frozenset({NodeRef("Person", "p3")}),
    }
)


def test_hit_validates_its_fields():
    assert _hit("p1").raw_value is None
    with pytest.raises(ValueError, match="graph label"):
        Hit("Company", "x", "SC01", "e")
    with pytest.raises(ValueError, match="empty"):
        Hit("Person", "", "SC01", "e")
    with pytest.raises(ValueError, match="evidence"):
        Hit("Person", "p", "SC01", "")


def test_record_nodes_include_claims_and_every_resolved_node():
    nodes = record_nodes(_rec("fraud", "F1", ["G2"], ["CL-1"]), KM)
    assert nodes == {NodeRef("Person", "p2"), NodeRef("Person", "p2bis"), NodeRef("Claim", "CL-1")}


def test_evaluate_counts_found_missed_and_trap_hits():
    records = [
        _rec("fraud", "F1", ["G1"]),
        _rec("fraud", "F2", ["G2"]),
        _rec("trap", "T1", ["G3", "G1"]),  # G1 also in a fraud pattern: not a trap hit
        _rec("fraud", "F9", ["G3"], code="SC03"),  # another scenario: ignored
    ]
    hits = [_hit("p2bis"), _hit("p3"), _hit("p1"), _hit("p1", code="SC03")]
    ev = evaluate("SC02", hits, records, KM)
    assert ev.found == ["F1", "F2"] and ev.missed == []
    assert [(t, h.entity_id) for t, h in ev.trap_hits] == [("T1", "p3")]
    assert ev.recall == 1.0
    assert "2/2 patterns found, 1 hits on legit traps" in ev.summary()

    ev = evaluate("SC02", [], records, KM)
    assert ev.missed == ["F1", "F2"] and ev.recall == 0.0


def test_unimplemented_scenario_is_an_expected_failure():
    def run(conn, as_of=None):
        raise NotImplementedError

    stub = SimpleNamespace(CODE="SC99", ENTITY_TYPES=("Person",), run=run)
    with pytest.raises(pytest.xfail.Exception, match="learning: SC99"):
        run_or_xfail(stub, None, None)


def test_scenarios_never_read_the_truth():
    """Same guard as er/ and graph/: no data_gen, no backtest, no `truth.` in scenarios/."""
    for path in Path("scenarios").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\btruth\s*\.", text), path
        for node in ast.walk(ast.parse(text)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] in ("data_gen", "backtest") for n in names), path


@pytest.mark.db
def test_harness_end_to_end_with_fake_scenarios(admin_conn, graph_conn, as_of):
    """An oracle flagging the SC03 patterns finds them all; one flagging traps is caught."""
    km = load_key_map(admin_conn)
    records = load_truth(admin_conn, "SC03")
    frauds = [r for r in records if r.kind == "fraud"]
    traps = [r for r in records if r.kind == "trap"]
    fraud_nodes = set().union(*(record_nodes(r, km) for r in frauds))

    def oracle(conn, as_of=None):
        return [Hit(n.label, n.key, "SC03", "oracle") for n in sorted(fraud_nodes)]

    def naive(conn, as_of=None):
        nodes = set().union(*(record_nodes(r, km) for r in traps)) - fraud_nodes
        return [Hit(n.label, n.key, "SC03", "naive") for n in sorted(nodes)]

    labels = ("Person", "Address", "Building", "Policy", "Claim")
    for run, missed, trapped in ((oracle, False, False), (naive, True, True)):
        module = SimpleNamespace(CODE="SC03", ENTITY_TYPES=labels, run=run)
        ev = evaluate("SC03", run_or_xfail(module, graph_conn, as_of), records, km)
        assert bool(ev.missed) is missed
        assert bool(ev.trap_hits) is trapped
