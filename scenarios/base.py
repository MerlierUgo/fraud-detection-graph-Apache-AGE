"""Output contract shared by every scenario (v2 spec: entity_type, entity_id, scenario_code,
evidence, raw_value).

A scenario module exposes:

    CODE: str                     # "SC03"
    ENTITY_TYPES: tuple[str, ...] # graph labels it may flag, e.g. ("LegalParty", "Claim")
    def run(conn, as_of: date | None = None) -> list[Hit]

`run` returns one Hit per flagged entity. The scoring (phase 5, later) combines hits; a
scenario does not score, it measures and explains.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import psycopg

from graph.model import NODES

LABELS = frozenset(n.label for n in NODES)


@dataclass(frozen=True)
class Hit:
    """One entity flagged by one scenario.

    entity_type   graph label of the flagged node (Person, LegalParty, Claim, Policy, ...)
    entity_id     its graph key (person_id, bce_number, claim_number, ... see graph.model)
    scenario_code the scenario that flags it ("SC03")
    evidence      why, for a human: the linked ids and the facts, e.g.
                  "address A12 shared by 3 unrelated holders: P1, P2, P3"
    raw_value     the measured quantity before any scoring (a count, a ratio, a score),
                  None when the scenario is a yes / no rule
    """

    entity_type: str
    entity_id: str
    scenario_code: str
    evidence: str
    raw_value: float | None = None

    def __post_init__(self) -> None:
        if self.entity_type not in LABELS:
            raise ValueError(f"entity_type must be a graph label, got {self.entity_type!r}")
        if not self.entity_id:
            raise ValueError("entity_id is empty")
        if not self.evidence:
            raise ValueError("a hit without evidence cannot be reviewed")


class Scenario(Protocol):
    CODE: str
    ENTITY_TYPES: tuple[str, ...]

    def run(self, conn: psycopg.Connection, as_of: date | None = None) -> list[Hit]: ...
