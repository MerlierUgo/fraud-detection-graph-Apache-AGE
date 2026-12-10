"""Each injected pattern is really detectable in the golden world, and benign look-alikes exist.

These tests check the *generator*, from the ground truth. Detection from the noisy
sources is the job of phases 3-5.
"""

from collections import Counter, defaultdict

import pytest

from data_gen.patterns import PATTERN_TYPES


def _records(world, ptype, kind="fraud"):
    recs = [r for r in world.truth if r.kind == kind and r.pattern_type == ptype]
    assert recs, f"no {kind} record of type {ptype}"
    return recs


def _claims(world, rec):
    by_number = {c.claim_number: c for c in world.claims.values()}
    return [by_number[n] for n in rec.claim_ids]


@pytest.mark.parametrize("ptype", PATTERN_TYPES)
def test_every_pattern_present_with_fraud_claims(world, ptype):
    for rec in _records(world, ptype):
        claims = _claims(world, rec)
        assert claims, rec
        assert all(c.is_fraud for c in claims)


def test_all_fraud_claims_are_explained(world):
    explained = {n for r in world.truth if r.kind == "fraud" for n in r.claim_ids}
    assert {c.claim_number for c in world.claims.values() if c.is_fraud} == explained


def test_addr_shared(world):
    for rec in _records(world, "ADDR_SHARED"):
        (aid,) = rec.entity_ids["address"]
        residents = [p for p in world.persons.values() if any(a == aid for _, a in p.addresses)]
        assert len(residents) >= 5
        assert len({p.household_id for p in residents}) == len(residents)  # nobody related
        assert world.addresses[aid].building_id is None or len({world.addresses[aid].box}) == 1


def test_vehicle_multi_claim(world):
    for rec in _records(world, "VEHICLE_MULTI_CLAIM"):
        (vid,) = rec.entity_ids["vehicle"]
        holders = {p.holder_id for p in world.policies.values() if p.vehicle_id == vid}
        assert len(holders) >= 3
        assert len(_claims(world, rec)) >= 3
        assert (
            len({plate for _, plate in world.vehicles[vid].plates}) >= 3
        )  # only the VIN links them


def test_recurring_group(world):
    for rec in _records(world, "RECURRING_GROUP"):
        claims = _claims(world, rec)
        counts = Counter(
            p.person_id
            for c in claims
            for p in c.parties
            if p.role != "insured" and p.role != "driver"
        )
        assert sum(1 for n in counts.values() if n >= 2) >= 2
        # every person listed really shows up: a party of a claim, or the front holding it
        holders = {world.policies[c.policy_id].holder_id for c in claims}
        assert set(rec.entity_ids["person"]) <= set(counts) | holders


def test_quick_claim(world):
    for rec in _records(world, "QUICK_CLAIM"):
        first = min(_claims(world, rec), key=lambda c: c.occurrence_date)
        assert (first.occurrence_date - world.policies[first.policy_id].start_date).days <= 25


def test_reapply_after_refusal(world):
    for rec in _records(world, "REAPPLY_AFTER_REFUSAL"):
        (pid,) = rec.entity_ids["person"]
        person = world.persons[pid]
        new = world.policies[rec.entity_ids["policy"][-1]]
        assert new.holder_identity is not None and new.holder_identity != person.identity
        prior = [
            a for a in world.applications.values() if a.person_id == pid and a.decision == "refused"
        ]
        terminated = [
            p
            for p in world.policies.values()
            if p.holder_id == pid and p.termination_reason in ("insurer_claims", "insurer_fraud")
        ]
        assert prior or terminated


def test_role_swap(world):
    for rec in _records(world, "ROLE_SWAP"):
        a, b = rec.entity_ids["person"]
        roles = [{(p.person_id, p.role) for p in c.parties} for c in _claims(world, rec)]
        assert any({(a, "insured"), (b, "third_party")} <= r for r in roles)
        assert any({(b, "insured"), (a, "third_party")} <= r for r in roles)


def test_intermediary_cluster_vs_large_brokers(world):
    """Signal = claims during the first policy year, per policy (not raw volume)."""
    from datetime import timedelta

    def first_year_rate(broker_id):
        pols = {
            p.policy_id: p
            for p in world.policies.values()
            if p.broker_id == broker_id
            and world.cfg.start <= p.start_date <= world.cfg.end - timedelta(days=365)
        }
        n = sum(
            1
            for c in world.claims.values()
            if c.policy_id in pols
            and (c.occurrence_date - pols[c.policy_id].start_date).days <= 365
        )
        return n / max(len(pols), 1)

    for rec in _records(world, "INTERMEDIARY_CLUSTER"):
        claims = _claims(world, rec)
        assert len({c.garage_id for c in claims}) == 1
        assert len({c.expert_id for c in claims}) == 1
        assert first_year_rate(rec.entity_ids["broker"][0]) >= 0.5
    for rec in _records(world, "LARGE_BROKER", kind="trap"):
        assert first_year_rate(rec.entity_ids["broker"][0]) < 0.3


def test_rsr_proximity(world):
    rsr_persons = {e.person_id for e in world.rsr if e.person_id}
    for rec in _records(world, "RSR_PROXIMITY"):
        r = rec.entity_ids["person"][0]
        assert r in rsr_persons
        for c in _claims(world, rec):
            in_claim = any(p.person_id == r for p in c.parties)
            insured = next(p for p in c.parties if p.role == "insured")
            same_address = (
                world.persons[insured.person_id].addresses[0][1] == world.persons[r].addresses[0][1]
            )
            assert in_claim or same_address


def _has_cycle(edges: dict[str, list[str]]) -> bool:
    state: dict[str, int] = {}

    def visit(n):
        state[n] = 1
        for m in edges.get(n, []):
            if state.get(m) == 1 or (m not in state and visit(m)):
                return True
        state[n] = 2
        return False

    return any(n not in state and visit(n) for n in list(edges))


def test_company_structures(world):
    owns = defaultdict(list)
    for s in world.shareholdings:
        if s.holder_kind == "company":
            owns[s.holder_id].append(s.company_id)
    for rec in _records(world, "CIRCULAR_OWNERSHIP"):
        sub = {
            c: [o for o in owns[c] if o in rec.entity_ids["company"]]
            for c in rec.entity_ids["company"]
        }
        assert _has_cycle(sub)
    for rec in _records(world, "DIRECTOR_OVERLAP"):
        directors = defaultdict(set)
        for d in world.directorships:
            if d.company_id in rec.entity_ids["company"]:
                directors[d.person_id].add(d.company_id)
        assert max(len(v) for v in directors.values()) >= 3
    for rec in _records(world, "HOLDING_GROUP", kind="trap"):  # look-alike: tree, no cycle
        sub = {
            c: [o for o in owns[c] if o in rec.entity_ids["company"]]
            for c in rec.entity_ids["company"]
        }
        assert not _has_cycle(sub)


def test_company_risk(world):
    for rec in _records(world, "DISTRESSED_COMPANY"):
        c = world.companies[rec.entity_ids["company"][0]]
        assert c.status == "in_difficulty" and c.equity_eur < 0
    for rec in _records(world, "MICRO_COMPANY"):
        c = world.companies[rec.entity_ids["company"][0]]
        first_claim = min(cl.occurrence_date for cl in _claims(world, rec))
        assert c.employees <= 1 and (first_claim - c.founded).days < 900


def test_bridge_person(world):
    by_claim = defaultdict(set)
    for r in world.truth:
        if r.kind == "fraud" and r.pattern_type != "BRIDGE_PERSON":
            for n in r.claim_ids:
                by_claim[n].add(r.record_id)
    for rec in _records(world, "BRIDGE_PERSON"):
        networks = set().union(*(by_claim[n] for n in rec.claim_ids))
        assert len(networks) >= 2


@pytest.mark.parametrize(
    "btype",
    [
        "APARTMENT_BUILDING",
        "LARGE_HOUSEHOLD",
        "LEASING_FLEET",
        "LARGE_BROKER",
        "LARGE_GARAGE",
        "HOLDING_GROUP",
        "RSR_NO_ACTIVITY",
        "EARLY_CLAIM_HONEST",
    ],
)
def test_benign_lookalikes_present(world, btype):
    _records(world, btype, kind="trap")


def test_apartment_buildings_have_distinct_boxes(world):
    for rec in _records(world, "APARTMENT_BUILDING", kind="trap"):
        boxes = [world.addresses[a].box for a in rec.entity_ids["address"]]
        assert len(set(boxes)) == len(boxes)


def test_leasing_cars_keep_their_plate(world):
    for rec in _records(world, "LEASING_FLEET", kind="trap"):
        for vid in rec.entity_ids.get("vehicle", []):
            assert len(world.vehicles[vid].plates) == 1
