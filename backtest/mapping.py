"""Golden ids of the ground truth -> keys of the graph nodes.

`truth.injected_patterns` / `truth.legit_traps` name GOLDEN entities (PER000123, COM000045...).
The graph holds RESOLVED entities whose keys come from entity resolution and are not stable
from one run to the next (docs/entity_resolution.md, E12). This module joins the two, every
time, through the path the pipeline itself followed:

    truth.entity_map (source record -> golden id)
      -> raw_vault hub (source record -> hash key)
      -> er.*_xref / er.* (hash key -> resolved id)
      -> graph key (person_id, bce_number, claim_number...)

A golden entity may map to SEVERAL nodes (ER missed a link: one person, two nodes) or to
none. "None" has two meanings the map keeps apart: the entity never appeared in any source
(an empty flat of an apartment building, a child of a household: `observed` is False), or
the pipeline lost it (observed, yet no node). The caller reports both, never hides them.
Reads schema `truth`: ADMIN role only, never imported by the pipeline.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import psycopg

from er.evaluate import PERSON_TABLES, VEHICLE_TABLES

# entity type of truth.*.entity_ids -> SQL returning (golden_id, label, key)
_ADDRESS_SOURCES = {
    # (source_sat, hub of the parent, its business key column) -> truth source table
    "sat_party_pa": ("raw_vault.hub_party", "party_hk", "party_key", "stg.pa_party"),
    "sat_party_cl": ("raw_vault.hub_party", "party_hk", "party_key", "stg.cl_claim_party"),
    "sat_party_crm": ("raw_vault.hub_party", "party_hk", "party_key", "stg.crm_application"),
    "sat_policy_pa": ("raw_vault.hub_policy", "policy_hk", "policy_number", "stg.pa_policy"),
}


def _case(column: str, mapping: dict[str, str]) -> str:
    whens = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in mapping.items())
    return f"CASE {column} {whens} END"


def _address_sql() -> str:
    parts = []
    for sat, (hub, hk, bk, table) in _ADDRESS_SOURCES.items():
        for col, label in (("address_id", "Address"), ("building_id", "Building")):
            parts.append(
                f"""SELECT t.golden_id, '{label}', m.{col}::text
                    FROM er.address_mention m
                    JOIN {hub} h ON h.{hk} = m.parent_hk
                    JOIN truth.entity_map t
                      ON t.entity_type = 'address' AND t.source_table = '{table}'
                     AND t.source_key = h.{bk} AND t.extract_date = m.load_dts::date
                    WHERE m.source_sat = '{sat}' AND m.{col} IS NOT NULL"""
            )
    return "\nUNION\n".join(parts)


QUERIES: dict[str, str] = {
    "person": f"""
        SELECT DISTINCT t.golden_id, 'Person', x.person_id
        FROM er.person_mention m
        JOIN er.person_xref x USING (party_hk)
        JOIN truth.entity_map t
          ON t.entity_type = 'person' AND t.source_key = m.party_key
         AND t.source_table = {_case("m.key_domain", PERSON_TABLES)}""",
    "vehicle": f"""
        SELECT DISTINCT t.golden_id, 'Vehicle', x.vehicle_id
        FROM raw_vault.hub_vehicle h
        JOIN er.vehicle_xref x USING (vehicle_hk)
        JOIN truth.entity_map t
          ON t.entity_type = 'vehicle' AND t.source_key = h.vehicle_key
         AND t.source_table = {_case("h.key_domain", VEHICLE_TABLES)}""",
    "address": _address_sql(),
    "company": """
        SELECT g.company_id, 'LegalParty', c.bce_number
        FROM truth.golden_company g
        JOIN er.company c ON c.bce = lpad(regexp_replace(g.bce, '[^0-9]', '', 'g'), 10, '0')""",
    "broker": """
        SELECT DISTINCT t.golden_id, 'Broker', h.broker_code
        FROM truth.entity_map t
        JOIN raw_vault.hub_broker h ON h.broker_code = t.source_key
        WHERE t.entity_type = 'broker' AND t.source_table = 'stg.pa_broker'""",
    "policy": """
        SELECT DISTINCT t.golden_id, 'Policy', h.policy_number
        FROM truth.entity_map t
        JOIN raw_vault.hub_policy h ON h.policy_number = t.source_key
        WHERE t.entity_type = 'policy' AND t.source_table = 'stg.pa_policy'""",
    "expert": """
        SELECT DISTINCT t.golden_id, 'Person', 'EXP-' || e.expert_id
        FROM truth.entity_map t
        JOIN raw_vault.hub_claim c ON c.claim_number = t.source_key
        JOIN er.claim_expert e     ON e.claim_hk = c.claim_hk
        WHERE t.entity_type = 'expert' AND t.source_table = 'stg.cl_claim'""",
}
ENTITY_TYPES = tuple(QUERIES)

# golden entities seen by at least one source system (companies: all are in Graydon)
OBSERVED_SQL = """
    SELECT DISTINCT entity_type, golden_id FROM truth.entity_map
    UNION SELECT 'company', company_id FROM truth.golden_company"""
# (person, address) pairs some source record shows: a person who left a building before the
# history starts was never seen there, so no LIVES_AT edge can exist
RESIDENCES_SQL = """
    SELECT DISTINCT tp.golden_id, ta.golden_id
    FROM truth.entity_map tp
    JOIN truth.entity_map ta
      ON ta.entity_type = 'address' AND ta.source_table = tp.source_table
     AND ta.source_key = tp.source_key
    WHERE tp.entity_type = 'person'"""


@dataclass(frozen=True, order=True)
class NodeRef:
    """One node of the graph, by label and business key (graph.model NodeSpec.key)."""

    label: str
    key: str


@dataclass
class KeyMap:
    """(entity_type, golden_id) -> graph nodes. Claims need no map: their key is the number."""

    nodes: dict[tuple[str, str], frozenset[NodeRef]] = field(default_factory=dict)
    observed: frozenset[tuple[str, str]] = frozenset()
    residences: frozenset[tuple[str, str]] = frozenset()  # (person, address) golden ids

    def of(self, entity_type: str, golden_id: str) -> frozenset[NodeRef]:
        if entity_type not in ENTITY_TYPES:
            raise KeyError(f"Unknown entity type: {entity_type!r}")
        return self.nodes.get((entity_type, golden_id), frozenset())

    def is_observed(self, entity_type: str, golden_id: str) -> bool:
        """False when no source system ever mentions this golden entity."""
        return (entity_type, golden_id) in self.observed

    def of_record(self, entity_ids: dict[str, list[str]]) -> dict[str, dict[str, frozenset]]:
        """{entity_type: {golden_id: nodes}} for one truth record."""
        return {
            etype: {gid: self.of(etype, gid) for gid in gids} for etype, gids in entity_ids.items()
        }


def load_key_map(conn: psycopg.Connection) -> KeyMap:
    """Build the map for every entity type (a few queries, the whole dataset at once)."""
    acc: dict[tuple[str, str], set[NodeRef]] = defaultdict(set)
    for etype, sql in QUERIES.items():
        for golden_id, label, key in conn.execute(sql):
            acc[(etype, golden_id)].add(NodeRef(label, key))
    observed = frozenset((t, g) for t, g in conn.execute(OBSERVED_SQL))
    residences = frozenset((p, a) for p, a in conn.execute(RESIDENCES_SQL))
    return KeyMap({k: frozenset(v) for k, v in acc.items()}, observed, residences)
