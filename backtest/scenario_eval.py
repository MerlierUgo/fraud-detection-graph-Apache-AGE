"""Score a scenario's hits against the truth: true positives found, legit traps flagged.

For one scenario code:
    found      injected patterns with at least one hit on one of their nodes
    missed     injected patterns with no hit at all (recall gap)
    trap_hits  hits on a node of a legit trap of the same code that belongs to no injected
               pattern (the look-alike the scenario must NOT flag)
A hit on a node that is in no truth record is neither: it may be noise or an honest case
the generator did not label, and the scoring phase decides. ADMIN side (truth), never
imported by the pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backtest.mapping import KeyMap, NodeRef
from backtest.truth import TruthRecord
from scenarios.base import Hit


def record_nodes(record: TruthRecord, km: KeyMap) -> frozenset[NodeRef]:
    """Every graph node of a truth record: its mapped entities and its claims."""
    refs: set[NodeRef] = {NodeRef("Claim", n) for n in record.claim_ids}
    for etype, gids in record.entity_ids.items():
        for gid in gids:
            refs |= km.of(etype, gid)
    return frozenset(refs)


@dataclass
class Evaluation:
    code: str
    found: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    trap_hits: list[tuple[str, Hit]] = field(default_factory=list)  # (trap pattern_id, hit)

    @property
    def recall(self) -> float:
        n = len(self.found) + len(self.missed)
        return len(self.found) / n if n else 1.0

    def summary(self) -> str:
        return (
            f"{self.code}: {len(self.found)}/{len(self.found) + len(self.missed)} patterns "
            f"found, {len(self.trap_hits)} hits on legit traps"
        )


def evaluate(code: str, hits: list[Hit], records: list[TruthRecord], km: KeyMap) -> Evaluation:
    ev = Evaluation(code)
    hit_nodes = {NodeRef(h.entity_type, h.entity_id): h for h in hits if h.scenario_code == code}
    frauds = [r for r in records if r.kind == "fraud" and r.scenario_code == code]
    traps = [r for r in records if r.kind == "trap" and r.scenario_code == code]
    fraud_nodes: set[NodeRef] = set()
    for r in frauds:
        nodes = record_nodes(r, km)
        fraud_nodes |= nodes
        (ev.found if nodes & hit_nodes.keys() else ev.missed).append(r.pattern_id)
    for r in traps:
        for ref in sorted((record_nodes(r, km) - fraud_nodes) & hit_nodes.keys()):
            ev.trap_hits.append((r.pattern_id, hit_nodes[ref]))
    return ev
