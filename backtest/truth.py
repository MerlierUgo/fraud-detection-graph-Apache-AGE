"""Read the truth records (injected patterns and legit traps). ADMIN role only."""

from __future__ import annotations

from dataclasses import dataclass

import psycopg

TABLES = {"fraud": "truth.injected_patterns", "trap": "truth.legit_traps"}


@dataclass(frozen=True)
class TruthRecord:
    kind: str  # fraud (true positive of its scenario) | trap (look-alike it must not flag)
    scenario_code: str
    pattern_id: str
    pattern_type: str
    description: str
    entity_ids: dict[str, list[str]]  # golden ids, by entity type
    claim_ids: list[str]  # claim numbers (= Claim keys in the graph)


def load_truth(conn: psycopg.Connection, scenario_code: str | None = None) -> list[TruthRecord]:
    """Every truth record, or those of one scenario, ordered by kind then pattern_id."""
    out: list[TruthRecord] = []
    for kind, table in TABLES.items():
        rows = conn.execute(
            f"SELECT scenario_code, pattern_id, pattern_type, coalesce(description, ''), "
            f"entity_ids, claim_ids FROM {table} "
            "WHERE %(code)s::text IS NULL OR scenario_code = %(code)s ORDER BY pattern_id",
            {"code": scenario_code},
        ).fetchall()
        out += [TruthRecord(kind, *r) for r in rows]
    return out
