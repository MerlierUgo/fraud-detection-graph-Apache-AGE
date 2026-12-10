"""Declarative model of the fraud graph (docs/graph_model.md).

The model says WHAT the graph contains; `graph/load.py` knows HOW to load it.

* A node label is fed by one SQL file returning one row per node. The `key` column is the
  stable business identifier (an ER id or a vault business key); every column becomes a
  property of the node.
* An edge label may have several `EdgeSpec`, one per (source label, target label) pair: AGE
  edges are typed by label only, so `HOLDS` links Person -> Policy and LegalParty -> Policy.
  Each SQL file returns `src`, `dst` (the keys of both ends) and the edge properties.

Every SQL file reads `er.*`, `biz_vault.*` or `raw_vault.*`, never `truth`
(tests/graph/test_graph_model.py checks it).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SQL_DIR = Path("sql/graph")


@dataclass(frozen=True)
class NodeSpec:
    label: str
    key: str  # column (and property) that identifies the node
    sql: str  # file under sql/graph/nodes/

    @property
    def path(self) -> Path:
        return SQL_DIR / "nodes" / self.sql


@dataclass(frozen=True)
class EdgeSpec:
    label: str
    src: str  # node label of the start vertex
    dst: str  # node label of the end vertex
    sql: str  # file under sql/graph/edges/, columns: src, dst, then properties

    @property
    def path(self) -> Path:
        return SQL_DIR / "edges" / self.sql


NODES: tuple[NodeSpec, ...] = (
    # claim core (delivery 1); Person also holds the claims experts (EXP- keys, G13)
    NodeSpec("Person", "person_id", "person.sql"),
    NodeSpec("Claim", "claim_number", "claim.sql"),
    NodeSpec("Policy", "policy_number", "policy.sql"),
    NodeSpec("Vehicle", "vehicle_id", "vehicle.sql"),
    NodeSpec("Address", "address_id", "address.sql"),
    # delivery 2: buildings, companies, brokers, applications (names of the v2 spec)
    NodeSpec("Building", "building_id", "building.sql"),
    NodeSpec("LegalParty", "bce_number", "legal_party.sql"),
    NodeSpec("Broker", "broker_code", "broker.sql"),
    NodeSpec("Application", "application_number", "application.sql"),
)

EDGES: tuple[EdgeSpec, ...] = (
    # claim core: parties (persons, experts) and garages are all INVOLVED_IN {role} (G9, G13)
    EdgeSpec("INVOLVED_IN", "Person", "Claim", "involved_in.sql"),
    EdgeSpec("INVOLVED_IN", "LegalParty", "Claim", "involved_in_repairer.sql"),
    EdgeSpec("ON_POLICY", "Claim", "Policy", "on_policy.sql"),
    EdgeSpec("HOLDS", "Person", "Policy", "holds_person.sql"),
    EdgeSpec("HOLDS", "LegalParty", "Policy", "holds_company.sql"),
    EdgeSpec("COVERS", "Policy", "Vehicle", "covers.sql"),
    EdgeSpec("CONCERNS_VEHICLE", "Claim", "Vehicle", "concerns_vehicle.sql"),
    EdgeSpec("LIVES_AT", "Person", "Address", "lives_at_address.sql"),
    EdgeSpec("RISK_AT", "Policy", "Address", "risk_at_address.sql"),
    # addresses at building level (G12)
    EdgeSpec("IN_BUILDING", "Address", "Building", "in_building.sql"),
    EdgeSpec("LIVES_AT", "Person", "Building", "lives_at_building.sql"),
    EdgeSpec("RISK_AT", "Policy", "Building", "risk_at_building.sql"),
    # companies: registered office, directors, parent companies (G16)
    EdgeSpec("REGISTERED_AT", "LegalParty", "Address", "registered_at.sql"),
    EdgeSpec("DIRECTOR_OF", "Person", "LegalParty", "director_of.sql"),
    EdgeSpec("SUBSIDIARY_OF", "LegalParty", "LegalParty", "subsidiary_of.sql"),
    # brokers (G13)
    EdgeSpec("PLACED", "Broker", "Policy", "placed.sql"),
    EdgeSpec("BROKER_COMPANY", "Broker", "LegalParty", "broker_company.sql"),
    # applications (G17)
    EdgeSpec("APPLIED", "Person", "Application", "applied.sql"),
    EdgeSpec("FOR_VEHICLE", "Application", "Vehicle", "for_vehicle.sql"),
    EdgeSpec("VIA_BROKER", "Application", "Broker", "via_broker.sql"),
    EdgeSpec("RESULTED_IN", "Application", "Policy", "resulted_in.sql"),
    # entity resolution doubt (G14)
    EdgeSpec("POSSIBLY_SAME", "Person", "Person", "possibly_same.sql"),
)


def node(label: str) -> NodeSpec:
    for n in NODES:
        if n.label == label:
            return n
    raise KeyError(f"Unknown node label: {label!r}")


def edge_labels() -> list[str]:
    """Distinct edge labels, in model order."""
    return list(dict.fromkeys(e.label for e in EDGES))
