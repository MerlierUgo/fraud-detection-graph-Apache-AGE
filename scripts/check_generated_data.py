"""Check that every injected pattern and every legit trap made it into the graph: `make check-data`.

QA of the generator + pipeline, NOT a detector. Every check starts from the ids the truth
gives (golden ids mapped by backtest.mapping, claim numbers) and asks "is this node / this
edge between these known nodes there?". Finding the patterns without the ids is phase 5.

Per truth record:
    nodes      every claim, and every golden entity seen by a source, maps to at least one
               graph node (an entity no source ever mentions, like an empty flat of an
               apartment building, is counted as "unseen": the pipeline could not know it)
    structure  edges the pattern is made of, between the record's own nodes (EXPECTATIONS)

Exit code (CLAUDE.md job convention): 0 all present, 1 a node is missing (the pattern cannot
be found by any scenario), 2 a structural edge is missing (pattern weakened, e.g. by ER).
Runs with the ADMIN role (reads schema `truth`); never part of the pipeline.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass, field

import psycopg

from backtest.mapping import KeyMap, NodeRef, load_key_map
from backtest.truth import TruthRecord, load_truth
from core.config import Role
from core.db import age_session, cypher
from graph.model import NODES

KEYS = {n.label: n.key for n in NODES}


@dataclass(frozen=True)
class Expect:
    """`(a)-[:edge]->(b)` must exist between the record's own a-entities and b-entities.

    rule: each_a = every golden a is linked to some b; each_b = every golden b is linked to
    some a; min_a:N = at least N distinct golden a are linked.
    Only entities some source saw count: a flatmate who is no customer of ours cannot be
    linked, and when a whole side is unseen the expectation does not apply.
    """

    a: str  # entity type, or "claim"
    edge: str
    b: str
    rule: str

    def __str__(self) -> str:
        return f"({self.a})-[:{self.edge}]->({self.b}) {self.rule}"


# Edges each generator pattern is made of (pattern_type -> expectations). Patterns absent
# here are checked for their nodes only.
EXPECTATIONS: dict[str, tuple[Expect, ...]] = {
    # SC03 shared address and its traps: every resident we know of lives there
    "ADDR_SHARED": (Expect("person", "LIVES_AT", "address", "each_a"),),
    "APARTMENT_BUILDING": (Expect("person", "LIVES_AT", "address", "each_a"),),
    "COLOCATION": (Expect("person", "LIVES_AT", "address", "each_a"),),
    # SC02 / SC13 / SC19: the persons are parties of the record's claims
    "RECURRING_GROUP": (Expect("person", "INVOLVED_IN", "claim", "each_b"),),
    "BRIDGE_PERSON": (Expect("person", "INVOLVED_IN", "claim", "each_b"),),
    "ROLE_SWAP": (
        Expect("person", "INVOLVED_IN", "claim", "each_a"),
        Expect("person", "INVOLVED_IN", "claim", "each_b"),
    ),
    # SC05: the quick claims hang on the new policy
    "QUICK_CLAIM": (Expect("claim", "ON_POLICY", "policy", "each_a"),),
    "EARLY_CLAIM_HONEST": (Expect("claim", "ON_POLICY", "policy", "each_a"),),
    # SC18: the claims concern the vehicle
    "VEHICLE_MULTI_CLAIM": (Expect("claim", "CONCERNS_VEHICLE", "vehicle", "each_a"),),
    # SC11 / SC14: companies tied by directors and parent companies
    "DIRECTOR_OVERLAP": (
        Expect("person", "DIRECTOR_OF", "company", "each_b"),
        Expect("company", "SUBSIDIARY_OF", "company", "min_a:1"),
    ),
    "CIRCULAR_OWNERSHIP": (
        Expect("person", "DIRECTOR_OF", "company", "each_b"),
        Expect("company", "SUBSIDIARY_OF", "company", "each_a"),
    ),
    "HOLDING_GROUP": (Expect("company", "SUBSIDIARY_OF", "company", "min_a:1"),),
    # SC16: the cluster's single expert and garage work on its claims
    "INTERMEDIARY_CLUSTER": (
        Expect("expert", "INVOLVED_IN", "claim", "each_a"),
        Expect("company", "INVOLVED_IN", "claim", "min_a:1"),
    ),
}


@dataclass
class Result:
    record: TruthRecord
    missing: list[str] = field(default_factory=list)  # blocking
    unseen: int = 0  # golden entities no source mentions (info)
    weak: list[str] = field(default_factory=list)  # warning

    @property
    def status(self) -> str:
        return "MISSING" if self.missing else "WEAK" if self.weak else "ok"


def _record_nodes(rec: TruthRecord, km: KeyMap) -> dict[str, dict[str, frozenset[NodeRef]]]:
    """Graph nodes of the record's entities that some source saw, plus its claims."""
    seen = {
        etype: [g for g in gids if km.is_observed(etype, g)]
        for etype, gids in rec.entity_ids.items()
    }
    nodes = km.of_record({etype: gids for etype, gids in seen.items() if gids})
    nodes["claim"] = {n: frozenset({NodeRef("Claim", n)}) for n in rec.claim_ids}
    return nodes


def existing_nodes(conn: psycopg.Connection, refs: set[NodeRef]) -> set[NodeRef]:
    """The subset of `refs` present in the graph (one query per label)."""
    by_label: dict[str, list[str]] = defaultdict(list)
    for r in refs:
        by_label[r.label].append(r.key)
    found: set[NodeRef] = set()
    for label, keys in by_label.items():
        key = KEYS[label]
        rows = cypher(
            conn, f"MATCH (n:{label}) WHERE n.{key} IN $keys RETURN n.{key}", {"keys": keys}
        )
        found |= {NodeRef(label, k) for (k,) in rows}
    return found


def linked_pairs(
    conn: psycopg.Connection, exp: Expect, a_refs: set[NodeRef], b_refs: set[NodeRef]
) -> set[tuple[NodeRef, NodeRef]]:
    """Edges `exp.edge` from one of a_refs to one of b_refs (by ids: no search)."""
    pairs: set[tuple[NodeRef, NodeRef]] = set()
    for la in {r.label for r in a_refs}:
        for lb in {r.label for r in b_refs}:
            ka, kb = KEYS[la], KEYS[lb]
            rows = cypher(
                conn,
                f"MATCH (a:{la})-[:{exp.edge}]->(b:{lb}) "
                f"WHERE a.{ka} IN $a AND b.{kb} IN $b RETURN a.{ka}, b.{kb}",
                {
                    "a": [r.key for r in a_refs if r.label == la],
                    "b": [r.key for r in b_refs if r.label == lb],
                },
                columns=("a", "b"),
            )
            pairs |= {(NodeRef(la, a), NodeRef(lb, b)) for a, b in rows}
    return pairs


def check_expectation(
    conn: psycopg.Connection,
    exp: Expect,
    record: TruthRecord,
    nodes: dict[str, dict[str, frozenset[NodeRef]]],
    km: KeyMap,
) -> str | None:
    """None when met, else a short reason."""
    a_side, b_side = nodes.get(exp.a, {}), nodes.get(exp.b, {})
    if exp.edge == "LIVES_AT":  # only residences a source actually shows
        a_side = {
            g: refs for g, refs in a_side.items() if any((g, b) in km.residences for b in b_side)
        }
    for etype, side in ((exp.a, a_side), (exp.b, b_side)):
        if not side:
            declared = etype == "claim" or etype in record.entity_ids
            return None if declared else f"{exp}: record has no {etype}"
    a_refs = set().union(*a_side.values())
    b_refs = set().union(*b_side.values())
    pairs = linked_pairs(conn, exp, a_refs, b_refs)
    linked_a = {g for g, refs in a_side.items() if any(a in refs for a, _ in pairs)}
    linked_b = {g for g, refs in b_side.items() if any(b in refs for _, b in pairs)}
    rule, _, arg = exp.rule.partition(":")
    if rule == "each_a" and len(linked_a) < len(a_side):
        return f"{exp}: {len(linked_a)}/{len(a_side)}"
    if rule == "each_b" and len(linked_b) < len(b_side):
        return f"{exp}: {len(linked_b)}/{len(b_side)}"
    if rule == "min_a" and len(linked_a) < int(arg):
        return f"{exp}: {len(linked_a)} linked"
    return None


def check(conn: psycopg.Connection, records: list[TruthRecord], km: KeyMap) -> list[Result]:
    per_record = {r.pattern_id: _record_nodes(r, km) for r in records}
    wanted = {
        ref
        for nodes in per_record.values()
        for by_gid in nodes.values()
        for refs in by_gid.values()
        for ref in refs
    }
    present = existing_nodes(conn, wanted)
    results = []
    for rec in records:
        nodes = per_record[rec.pattern_id]
        n_seen = sum(len(v) for k, v in nodes.items() if k != "claim")
        res = Result(rec, unseen=sum(map(len, rec.entity_ids.values())) - n_seen)
        for etype, by_gid in nodes.items():
            for gid, refs in by_gid.items():
                if not refs & present:
                    res.missing.append(f"{etype} {gid}: no graph node")
        if not res.missing:
            for exp in EXPECTATIONS.get(rec.pattern_type, ()):
                reason = check_expectation(conn, exp, rec, nodes, km)
                if reason:
                    res.weak.append(reason)
        results.append(res)
    return results


def report(results: list[Result], verbose: bool) -> list[str]:
    lines = [
        f"{'scenario':8s} {'kind':5s} {'pattern_type':22s} {'records':>7s} "
        f"{'ok':>4s} {'weak':>4s} {'missing':>7s} {'unseen':>6s}"
    ]
    groups: dict[tuple[str, str, str], list[Result]] = defaultdict(list)
    for r in results:
        groups[(r.record.scenario_code, r.record.kind, r.record.pattern_type)].append(r)
    for (code, kind, ptype), rs in sorted(groups.items()):
        n = {s: sum(r.status == s for r in rs) for s in ("ok", "WEAK", "MISSING")}
        lines.append(
            f"{code:8s} {kind:5s} {ptype:22s} {len(rs):7d} "
            f"{n['ok']:4d} {n['WEAK']:4d} {n['MISSING']:7d} {sum(r.unseen for r in rs):6d}"
        )
    shown = [r for r in results if r.status != "ok"]
    if shown:
        lines.append("")
    for r in shown if verbose else shown[:20]:
        for reason in r.missing + r.weak:
            lines.append(
                f"  {r.status:7s} {r.record.pattern_id} ({r.record.pattern_type}) {reason}"
            )
    if not verbose and len(shown) > 20:
        lines.append(f"  ... {len(shown) - 20} more records (--verbose)")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.check_generated_data")
    parser.add_argument("--scenario", help="only this scenario code (e.g. SC03)")
    parser.add_argument("--verbose", action="store_true", help="list every record not ok")
    args = parser.parse_args(argv)

    with age_session(Role.ADMIN, autocommit=True) as conn:
        records = load_truth(conn, args.scenario)
        if not records:
            print(f"No truth record{' for ' + args.scenario if args.scenario else ''}.")
            return 1
        results = check(conn, records, load_key_map(conn))
    print("\n".join(report(results, args.verbose)))
    statuses = {r.status for r in results}
    code = 1 if "MISSING" in statuses else 2 if "WEAK" in statuses else 0
    print(f"\n{len(results)} records: exit {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
