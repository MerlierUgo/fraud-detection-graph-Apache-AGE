"""Back-test of entity resolution against the ground truth: `make er-eval`.

Runs with the ADMIN role, the only one allowed to read schema `truth`. Never part of the
pipeline: a job that could read the truth could (even by accident) learn from it.

Metrics, per entity type, on pairs of mentions (the standard way to score ER):
    precision  of the pairs we put in the same entity, share that really are the same
               (low precision = FALSE MERGES: two people fused, a fraud network invented)
    recall     of the pairs that really are the same, share we put together
               (low recall = MISSED LINKS: a fraudster's two identities stay apart)
    F1         harmonic mean of both
Computed from cluster sizes (sum of n(n-1)/2), never by listing every pair.

For persons, also:
    blocking recall   share of true pairs that blocking even proposed (directly or through
                      a chain of candidate pairs). A pair blocking misses can never be found
                      by the rules: below 100 %, improve blocking, not the rules.
    pattern recall    recall restricted to persons involved in injected fraud patterns: the
                      links the fraud scenarios of phase 5 depend on.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from core.config import Role
from core.db import connect

PERSON_TABLES = {
    "PA": "stg.pa_party",
    "CL": "stg.cl_claim_party",
    "CRM": "stg.crm_application",
    "GRAYDON_DIR": "ext.graydon_director",
    "GRAYDON_SH": "ext.graydon_shareholder",
    "RSR": "ext.rsr_registration",
}
VEHICLE_TABLES = {
    "PA": "stg.pa_vehicle",
    "CL": "stg.cl_claim_vehicle",
    "CRM": "stg.crm_application",
}
ADDRESS_TABLES = {
    "sat_party_pa": "stg.pa_party",
    "sat_party_cl": "stg.cl_claim_party",
    "sat_party_crm": "stg.crm_application",
}


def _stable_hash(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


def _pairs(n: int) -> int:
    return n * (n - 1) // 2


@dataclass
class PairScore:
    tp: int
    predicted: int
    true: int

    @property
    def precision(self) -> float:
        return self.tp / self.predicted if self.predicted else 1.0

    @property
    def recall(self) -> float:
        return self.tp / self.true if self.true else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def line(self, label: str) -> str:
        return (
            f"| {label} | {self.precision:6.1%} | {self.recall:6.1%} | {self.f1:6.1%} "
            f"| {self.tp} / {self.predicted} / {self.true} |"
        )


def pair_score(rows: Iterable[tuple[str, str]]) -> PairScore:
    """rows: (predicted entity, true entity) per mention."""
    rows = list(rows)
    cells = Counter(rows)
    pred = Counter(p for p, _ in rows)
    gold = Counter(g for _, g in rows)
    return PairScore(
        tp=sum(_pairs(n) for n in cells.values()),
        predicted=sum(_pairs(n) for n in pred.values()),
        true=sum(_pairs(n) for n in gold.values()),
    )


@dataclass
class Mention:
    key: str
    domain: str
    pred: str
    gold: str
    label: str = ""


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    scores: dict[str, PairScore] = field(default_factory=dict)
    extra: dict[str, float] = field(default_factory=dict)

    def add(self, *lines: str) -> None:
        self.lines.extend(lines)


def _components(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> dict[str, str]:
    parent = {n: n for n in nodes}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return {n: find(n) for n in parent}


# ------------------------------------------------------------------------ persons


def person_mentions(conn) -> list[Mention]:
    cases = " ".join(f"WHEN '{d}' THEN '{t}'" for d, t in PERSON_TABLES.items())
    rows = conn.execute(
        f"""SELECT m.party_hk, m.key_domain, x.person_id,
                   coalesce(t.golden_id, 'UNMAPPED:' || m.party_hk),
                   concat_ws(' ', m.first_name, m.last_name, m.birth_date, m.postcode)
            FROM er.person_mention m
            JOIN er.person_xref x USING (party_hk)
            LEFT JOIN truth.entity_map t
                   ON t.entity_type = 'person' AND t.source_key = m.party_key
                  AND t.source_table = CASE m.key_domain {cases} END"""
    ).fetchall()
    return [Mention(*r) for r in rows]


def evaluate_persons(conn, report: Report, examples: int) -> None:
    ms = person_mentions(conn)
    by_key = {m.key: m for m in ms}
    overall = pair_score((m.pred, m.gold) for m in ms)
    report.scores["person"] = overall

    # blocking: could the true pairs be reached through candidate pairs that are true?
    cand = conn.execute("SELECT party_hk_1, party_hk_2 FROM er.person_candidate").fetchall()
    true_cand = [(a, b) for a, b in cand if by_key[a].gold == by_key[b].gold]
    oracle = _components(by_key, true_cand)
    blocking = pair_score((oracle[m.key], m.gold) for m in ms)
    report.extra["person_blocking_recall"] = blocking.recall

    # persons involved in injected fraud patterns
    pattern_gold = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT jsonb_array_elements_text(entity_ids->'person') "
            "FROM truth.injected_patterns WHERE entity_ids ? 'person'"
        )
    }
    pattern = pair_score((m.pred, m.gold) for m in ms if m.gold in pattern_gold)
    report.scores["person (fraud patterns)"] = pattern

    report.add(
        "## Persons",
        "",
        f"{len(ms)} mentions, {len({m.gold for m in ms})} real persons, "
        f"{len({m.pred for m in ms})} resolved persons.",
        "",
        "| scope | precision | recall | F1 | pairs TP / predicted / true |",
        "|---|---|---|---|---|",
        overall.line("all mentions"),
        pattern.line("persons of injected fraud patterns"),
        "",
        f"Blocking recall (upper bound of recall): **{blocking.recall:.1%}**",
        "",
    )

    # recall per pair of systems: where are the missed links?
    gold_groups: dict[str, list[Mention]] = defaultdict(list)
    for m in ms:
        gold_groups[m.gold].append(m)
    found: Counter = Counter()
    total: Counter = Counter()
    missed: list[tuple[Mention, Mention]] = []
    for group in gold_groups.values():
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                key = " - ".join(sorted((a.domain, b.domain)))
                total[key] += 1
                if a.pred == b.pred:
                    found[key] += 1
                else:
                    missed.append((a, b))
    report.add("| systems | true pairs | recall |", "|---|---|---|")
    for key in sorted(total, key=lambda k: -total[k]):
        report.add(f"| {key} | {total[key]} | {found[key] / total[key]:.1%} |")
    report.add("")

    decisions = {
        (a, b): (d, s, r)
        for a, b, d, s, r in conn.execute(
            "SELECT party_hk_1, party_hk_2, decision, score, reasons FROM er.person_match"
        )
    }
    cand_set = set(cand)

    def why(a: Mention, b: Mention) -> str:
        k = (min(a.key, b.key), max(a.key, b.key))
        if k in decisions:
            d, s, r = decisions[k]
            return f"rules: {d} {s:.2f} {','.join(r)}"
        return "candidate, no decision" if k in cand_set else "NOT a candidate (blocking)"

    report.add(f"### Missed links (sample of {examples})", "")
    # one pair per real person, in a stable pseudo-random order: varied examples
    one_per_person = {}
    for a, b in sorted(missed, key=lambda p: (p[0].key, p[1].key)):
        one_per_person.setdefault(a.gold, (a, b))
    sample = sorted(one_per_person.values(), key=lambda p: _stable_hash(p[0].gold))
    for a, b in sample[:examples]:
        report.add(f"- `{a.domain}` {a.label}  <->  `{b.domain}` {b.label}  — {why(a, b)}")
    report.add("")

    pred_groups: dict[str, list[Mention]] = defaultdict(list)
    for m in ms:
        pred_groups[m.pred].append(m)
    false_merges = [g for g in pred_groups.values() if len({m.gold for m in g}) > 1]
    report.add(f"### False merges ({len(false_merges)} entities mix several real persons)", "")
    for g in sorted(false_merges, key=lambda g: -len(g))[:examples]:
        report.add("- " + "  |  ".join(f"`{m.domain}` {m.label}" for m in g))
    report.add("")


# --------------------------------------------------------------- other entity types


def evaluate_vehicles(conn, report: Report) -> None:
    cases = " ".join(f"WHEN '{d}' THEN '{t}'" for d, t in VEHICLE_TABLES.items())
    rows = conn.execute(
        f"""SELECT x.vehicle_id, coalesce(t.golden_id, 'UNMAPPED:' || h.vehicle_hk)
            FROM raw_vault.hub_vehicle h
            JOIN er.vehicle_xref x USING (vehicle_hk)
            LEFT JOIN truth.entity_map t
                   ON t.entity_type = 'vehicle' AND t.source_key = h.vehicle_key
                  AND t.source_table = CASE h.key_domain {cases} END"""
    ).fetchall()
    report.scores["vehicle"] = pair_score(rows)


def evaluate_addresses(conn, report: Report) -> None:
    cases = " ".join(f"WHEN '{s}' THEN '{t}'" for s, t in ADDRESS_TABLES.items())
    rows = conn.execute(
        f"""SELECT a.address_id, a.building_id, t.golden_id,
                   coalesce(g.building_id, g.address_id)
            FROM er.address_mention a
            JOIN raw_vault.hub_party h ON h.party_hk = a.parent_hk
            JOIN truth.entity_map t
              ON t.entity_type = 'address' AND t.source_key = h.party_key
             AND t.extract_date = a.load_dts::date
             AND t.source_table = CASE a.source_sat {cases} END
            JOIN truth.golden_address g ON g.address_id = t.golden_id
            WHERE a.source_sat IN ('sat_party_pa', 'sat_party_cl', 'sat_party_crm')"""
    ).fetchall()
    with_unit = [(r[0], r[2]) for r in rows if r[0] is not None]
    report.scores["address (dwelling)"] = pair_score(with_unit)
    report.scores["address (building)"] = pair_score((r[1], r[3]) for r in rows if r[1] is not None)
    report.extra["address_unit_coverage"] = len(with_unit) / len(rows) if rows else 0.0


def evaluate_garages_experts(conn, report: Report) -> None:
    rows = conn.execute(
        """SELECT g.company_hk, t.golden_id
           FROM er.claim_garage g
           JOIN raw_vault.hub_claim c USING (claim_hk)
           JOIN truth.entity_map t ON t.entity_type = 'company' AND t.source_table = 'stg.cl_claim'
                                  AND t.source_key = c.claim_number
           JOIN raw_vault.hub_company co ON co.company_hk = g.company_hk
           LEFT JOIN truth.golden_company gc
                  ON lpad(regexp_replace(gc.bce, '[^0-9]', '', 'g'), 10, '0') = co.bce
           WHERE gc.company_id IS DISTINCT FROM t.golden_id"""
    ).fetchall()
    (n_truth,) = conn.execute(
        "SELECT count(*) FROM truth.entity_map WHERE entity_type = 'company' "
        "AND source_table = 'stg.cl_claim'"
    ).fetchone()
    (n_found,) = conn.execute("SELECT count(*) FROM er.claim_garage").fetchone()
    report.extra["garage_wrong"] = len(rows)
    report.extra["garage_coverage"] = n_found / n_truth if n_truth else 1.0
    rows = conn.execute(
        """SELECT e.expert_id, t.golden_id
           FROM er.claim_expert e JOIN raw_vault.hub_claim c USING (claim_hk)
           JOIN truth.entity_map t ON t.entity_type = 'expert' AND t.source_table = 'stg.cl_claim'
                                  AND t.source_key = c.claim_number"""
    ).fetchall()
    report.scores["expert"] = pair_score(rows)


# --------------------------------------------------------------------------- main


def evaluate(examples: int = 10) -> Report:
    report = Report()
    with connect(Role.ADMIN) as conn:
        evaluate_persons(conn, report, examples)
        evaluate_vehicles(conn, report)
        evaluate_addresses(conn, report)
        evaluate_garages_experts(conn, report)
    summary = [
        "## Summary",
        "",
        "| entity | precision | recall | F1 | pairs TP / predicted / true |",
        "|---|---|---|---|---|",
        *(s.line(k) for k, s in report.scores.items()),
        "",
        f"- person blocking recall: {report.extra['person_blocking_recall']:.1%}",
        f"- addresses placed in a dwelling: {report.extra['address_unit_coverage']:.1%} "
        "(the others only in a building: box forgotten)",
        f"- claim garages resolved: {report.extra['garage_coverage']:.1%}, "
        f"wrong: {int(report.extra['garage_wrong'])}",
        "",
    ]
    report.lines = ["# Entity resolution — evaluation against the ground truth", "", *summary,
                    *report.lines]  # fmt: skip
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m er.evaluate", description="ER back-test")
    p.add_argument("--examples", type=int, default=10, help="error examples to show")
    p.add_argument("--out", type=Path, default=Path("reports/er_eval.md"))
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    report = evaluate(args.examples)
    text = "\n".join(report.lines) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    print(f"(written to {args.out})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
