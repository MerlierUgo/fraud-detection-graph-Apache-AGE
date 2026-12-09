"""Entity resolution job steps: SQL standardisation / blocking, Python rules, clustering.

    10 addresses        (SQL)    standardise, FR/NL street alias, buildings and dwellings
    20 person mentions  (SQL)    one standardised row per hub_party key
    30 person blocking  (SQL)    candidate pairs
       person rules     (Python) er/person_rules.score_pair on every candidate pair
       person clusters  (Python) constrained union-find -> er.person, er.person_xref
    40 vehicles         (SQL)    mentions + blocking
       vehicle rules    (Python) er/vehicle_rules.score_pair, then clustering
    50 companies        (SQL)    company profile, garage of each claim, experts

Everything is recomputed from the vault in ONE transaction: readers (graph loading) never
see a half-built ER, and a failed run leaves the previous result untouched.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg

from er import person_rules, vehicle_rules
from er.cluster import Edge, cluster
from er.model import Decision, PersonMention, VehicleMention

SQL_DIR = Path("sql/er")
STEPS_DIR = SQL_DIR / "steps"

# canonical value of an entity: most frequent value, ties broken by source reliability
SOURCE_PRIORITY = {"PA": 0, "CRM": 1, "GRAYDON_DIR": 2, "GRAYDON_SH": 3, "CL": 4, "RSR": 5}


class RulesNotImplementedError(Exception):
    pass


def apply_ddl(conn: psycopg.Connection) -> None:
    for f in sorted(SQL_DIR.glob("*.sql")):
        conn.execute(f.read_text(encoding="utf-8"))


def run_sql_step(conn: psycopg.Connection, name: str) -> None:
    conn.execute((STEPS_DIR / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- loading


def load_person_mentions(conn: psycopg.Connection) -> dict[str, PersonMention]:
    rows = conn.execute(
        """SELECT party_hk, key_domain, first_name, last_name, birth_date, gender, phone,
                  email, postcode, address_ids, building_ids, roles
           FROM er.person_mention"""
    ).fetchall()
    return {
        r[0]: PersonMention(
            party_hk=r[0], key_domain=r[1], first_name=r[2], last_name=r[3], birth_date=r[4],
            gender=r[5], phone=r[6], email=r[7], postcode=r[8], address_ids=frozenset(r[9]),
            building_ids=frozenset(r[10]), roles=frozenset(r[11]),
        )
        for r in rows
    }  # fmt: skip


def load_vehicle_mentions(conn: psycopg.Connection) -> dict[str, VehicleMention]:
    rows = conn.execute(
        "SELECT vehicle_hk, key_domain, plate, vin, make, model, policy_hks FROM er.vehicle_mention"
    ).fetchall()
    return {r[0]: VehicleMention(*r[:6], policy_hks=frozenset(r[6])) for r in rows}


# ----------------------------------------------------------------- pair scoring


def score_candidates(
    pairs: list[tuple[str, str]],
    mentions: dict[str, Any],
    rule: Callable[[Any, Any], Decision],
) -> list[tuple[str, str, Decision]]:
    out = []
    for i, (a, b) in enumerate(pairs):
        try:
            d = rule(mentions[a], mentions[b])
        except NotImplementedError as exc:
            if i == 0:
                raise RulesNotImplementedError(str(exc)) from exc
            raise
        except Exception as exc:  # a bug in the rules: say on which pair
            raise RuntimeError(
                f"{rule.__module__}.score_pair failed on ({a}, {b}): {exc!r}"
            ) from exc
        if not isinstance(d, Decision):
            raise TypeError(f"{rule.__module__}.score_pair must return a Decision, got {d!r}")
        out.append((a, b, d))
    return out


def write_matches(conn, table: str, cols: tuple[str, str], scored) -> None:
    conn.execute(f"TRUNCATE er.{table}")
    with conn.cursor().copy(
        f"COPY er.{table} ({cols[0]}, {cols[1]}, score, decision, reasons) FROM STDIN"
    ) as copy:
        for a, b, d in scored:
            copy.write_row((a, b, d.score, d.decision, list(d.reasons)))


def _canonical(values: list[tuple[int, Any]]) -> Any:
    """Most frequent non-null value; ties -> most reliable source."""
    counts = Counter(v for _, v in values if v is not None)
    if not counts:
        return None
    best_rank = {}
    for prio, v in values:
        if v is not None:
            best_rank[v] = min(best_rank.get(v, 99), prio)
    return min(counts, key=lambda v: (-counts[v], best_rank[v], str(v)))


# --------------------------------------------------------------------- persons


def resolve_persons(conn: psycopg.Connection, log, warn) -> dict[str, int]:
    mentions = load_person_mentions(conn)
    pairs = conn.execute(
        "SELECT party_hk_1, party_hk_2 FROM er.person_candidate ORDER BY 1, 2"
    ).fetchall()
    try:
        scored = score_candidates(pairs, mentions, person_rules.score_pair)
    except RulesNotImplementedError:
        warn(
            "er/person_rules.score_pair is not implemented yet: every person mention is "
            "kept as its own person (no merge). That is YOUR part of phase 3."
        )
        scored = []
    write_matches(conn, "person_match", ("party_hk_1", "party_hk_2"), scored)
    edges = [Edge(a, b, d.score, d.decision) for a, b, d in scored]
    entity, conf = cluster(mentions, edges)

    conn.execute("TRUNCATE er.person, er.person_xref")
    merged = {e for e, n in Counter(entity.values()).items() if n > 1}
    with conn.cursor().copy(
        "COPY er.person_xref (party_hk, person_id, method, confidence) FROM STDIN"
    ) as copy:
        for hk, pid in sorted(entity.items()):
            copy.write_row((hk, pid, "rules" if pid in merged else "singleton", conf[hk]))

    by_person: dict[str, list[PersonMention]] = defaultdict(list)
    for hk, pid in entity.items():
        by_person[pid].append(mentions[hk])
    with conn.cursor().copy(
        "COPY er.person (person_id, first_name, last_name, birth_date, n_mentions, domains) "
        "FROM STDIN"
    ) as copy:
        for pid, ms in sorted(by_person.items()):

            def pick(attr: str, ms=ms) -> Any:
                return _canonical([(SOURCE_PRIORITY[m.key_domain], getattr(m, attr)) for m in ms])

            copy.write_row((
                pid, pick("first_name"), pick("last_name"), pick("birth_date"), len(ms),
                sorted({m.key_domain for m in ms}),
            ))  # fmt: skip
    stats = {
        "mentions": len(mentions),
        "candidates": len(pairs),
        "matches": sum(d.decision == "match" for _, _, d in scored),
        "reviews": sum(d.decision == "review" for _, _, d in scored),
        "persons": len(by_person),
    }
    log("persons resolved", **stats)
    return stats


# -------------------------------------------------------------------- vehicles


def resolve_vehicles(conn: psycopg.Connection, log) -> dict[str, int]:
    mentions = load_vehicle_mentions(conn)
    pairs = conn.execute(
        "SELECT vehicle_hk_1, vehicle_hk_2 FROM er.vehicle_candidate ORDER BY 1, 2"
    ).fetchall()
    scored = score_candidates(pairs, mentions, vehicle_rules.score_pair)
    write_matches(conn, "vehicle_match", ("vehicle_hk_1", "vehicle_hk_2"), scored)
    entity, conf = cluster(mentions, [Edge(a, b, d.score, d.decision) for a, b, d in scored])

    conn.execute("TRUNCATE er.vehicle, er.vehicle_xref")
    merged = {e for e, n in Counter(entity.values()).items() if n > 1}
    by_vehicle: dict[str, list[VehicleMention]] = defaultdict(list)
    with conn.cursor().copy(
        "COPY er.vehicle_xref (vehicle_hk, vehicle_id, method, confidence) FROM STDIN"
    ) as copy:
        for hk, vid in sorted(entity.items()):
            copy.write_row((hk, vid, "rules" if vid in merged else "singleton", conf[hk]))
            by_vehicle[vid].append(mentions[hk])
    with conn.cursor().copy(
        "COPY er.vehicle (vehicle_id, vin, plates, make, model, n_mentions) FROM STDIN"
    ) as copy:
        for vid, ms in sorted(by_vehicle.items()):

            def pick(attr: str, ms=ms) -> Any:
                return _canonical([(SOURCE_PRIORITY[m.key_domain], getattr(m, attr)) for m in ms])

            plates = sorted({m.plate for m in ms if m.plate})
            copy.write_row((vid, pick("vin"), plates, pick("make"), pick("model"), len(ms)))
    stats = {
        "mentions": len(mentions),
        "candidates": len(pairs),
        "matches": sum(d.decision == "match" for _, _, d in scored),
        "vehicles": len(by_vehicle),
    }
    log("vehicles resolved", **stats)
    return stats


# ------------------------------------------------------------------------- run


def run_er(conn: psycopg.Connection, log, warn) -> dict[str, Any]:
    """All steps in the caller's transaction (commit is the caller's decision)."""
    metrics: dict[str, Any] = {}
    apply_ddl(conn)
    for step in ("10_addresses.sql", "20_person_mentions.sql", "30_person_blocking.sql"):
        run_sql_step(conn, step)
        log(f"step {step} done")
    metrics["addresses"] = dict(
        zip(
            ("mentions", "buildings", "addresses", "without_unit"),
            conn.execute(
                """SELECT (SELECT count(*) FROM er.address_mention),
                          (SELECT count(*) FROM er.building),
                          (SELECT count(*) FROM er.address),
                          (SELECT count(*) FROM er.address_mention WHERE address_id IS NULL)"""
            ).fetchone(),
            strict=True,
        )
    )
    metrics["persons"] = resolve_persons(conn, log, warn)
    run_sql_step(conn, "40_vehicles.sql")
    metrics["vehicles"] = resolve_vehicles(conn, log)
    run_sql_step(conn, "50_companies_experts.sql")
    metrics["companies"] = dict(
        zip(
            ("companies", "claim_garages", "experts"),
            conn.execute(
                """SELECT (SELECT count(*) FROM er.company),
                          (SELECT count(*) FROM er.claim_garage),
                          (SELECT count(*) FROM er.expert)"""
            ).fetchone(),
            strict=True,
        )
    )
    return metrics
