"""From pair decisions to entities: constrained union-find.

Merging every 'match' pair transitively (connected components) has a classic failure:
CHAINING. If A~B and B~C are each plausible, A and C end up in the same entity even when
the rules said A and C are clearly different people (father and son, twins...). One weak
link can glue two large clusters together.

Guard used here:
1. merge the strongest evidence first (pairs sorted by score, descending);
2. never merge two clusters if any member of one was judged 'non_match' with any member of
   the other (cannot-link constraint). The weaker merge is the one refused.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Edge:
    a: str
    b: str
    score: float
    decision: str


def cluster(nodes: Iterable[str], edges: Iterable[Edge]) -> tuple[dict[str, str], dict[str, float]]:
    """Return (node -> entity id, node -> confidence).

    Entity id = md5 of the smallest member key: deterministic for the same clusters.
    Confidence = score of the merge that attached the node (1.0 for singletons and for the
    node that "received" the merge).
    """
    nodes = sorted(set(nodes))
    parent = {n: n for n in nodes}
    members: dict[str, set[str]] = {n: {n} for n in nodes}
    cannot: dict[str, set[str]] = {n: set() for n in nodes}  # root -> roots it cannot join
    confidence = dict.fromkeys(nodes, 1.0)
    edges = list(edges)

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        if e.decision == "non_match":
            cannot[e.a].add(e.b)
            cannot[e.b].add(e.a)
    # cannot-link sets are kept per ROOT: start with node-level sets (each node is a root)

    for e in sorted(
        (e for e in edges if e.decision == "match"), key=lambda e: (-e.score, e.a, e.b)
    ):
        ra, rb = find(e.a), find(e.b)
        if ra == rb:
            continue
        if any(find(x) == rb for x in cannot[ra]):
            continue  # would put two mentions judged different in the same entity
        if len(members[ra]) < len(members[rb]):
            ra, rb = rb, ra
        parent[rb] = ra
        members[ra] |= members.pop(rb)
        cannot[ra] |= cannot.pop(rb)
        for n in members[ra]:
            if n in (e.a, e.b):
                confidence[n] = min(confidence[n], e.score)

    entity = {}
    for mem in members.values():
        eid = hashlib.md5(min(mem).encode()).hexdigest()
        for n in mem:
            entity[n] = eid
    return entity, confidence
