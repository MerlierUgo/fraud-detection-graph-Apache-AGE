"""Honest world + benign look-alikes, then fraud injection, then honest claims.

Benign look-alikes are deliberate: each one collides with the naive version of a fraud
scenario, so that scenarios have to be smarter than "same X => suspicious":

=====================  ===============================  ============================
benign look-alike       looks like                       real difference
=====================  ===============================  ============================
apartment building      ADDR_SHARED                      different boxes, real households
large household         ADDR_SHARED / RECURRING_GROUP    family links, same box
leasing fleet           VEHICLE_MULTI_CLAIM              same owner company, same plate
large broker / garage   INTERMEDIARY_CLUSTER             volume, but normal claim ratio
holding group           DIRECTOR_OVERLAP                 tree, no cycle, real activity
distressed company      DISTRESSED_COMPANY               no claims around it
RSR, no activity        RSR_PROXIMITY                    not connected to our claims
early honest claim      QUICK_CLAIM                      isolated, ordinary amount
=====================  ===============================  ============================
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from data_gen import patterns
from data_gen.config import GenConfig
from data_gen.factory import Factory
from data_gen.model import Company, Directorship, Identity, Person, RsrEntry, Shareholding, World

DIRECTOR_ROLES = ["administrateur", "gérant", "administrateur délégué"]


def build_world(cfg: GenConfig) -> World:
    f = Factory(cfg)
    market = build_market(f)
    build_population(f)
    build_policies(f, market)
    build_company_people(f)
    build_rsr_background(f)
    n_fraud = patterns.inject_all(f, budget=round(cfg.n_claims * cfg.fraud_rate))
    build_honest_claims(f, cfg.n_claims - n_fraud)
    record_benign(f, market)
    renumber(f.world)
    return f.world


def renumber(w: World) -> None:
    """Business numbers follow chronology, never creation order: otherwise injected fraud
    (created before honest claims) would have the lowest claim numbers - a leak."""
    per_year: dict[int, int] = defaultdict(int)
    mapping = {}
    for c in sorted(w.claims.values(), key=lambda c: (c.report_date, c.claim_id)):
        per_year[c.report_date.year] += 1
        new = f"CL-{c.report_date.year}-{per_year[c.report_date.year]:06d}"
        mapping[c.claim_number] = new
        c.claim_number = new
    for rec in w.truth:
        rec.claim_ids = [mapping[n] for n in rec.claim_ids]
    for i, e in enumerate(sorted(w.rsr, key=lambda e: (e.registration_date, e.rsr_id)), start=1):
        e.rsr_id = f"RSR{e.registration_date.year}{i:06d}"
    for i, pol in enumerate(
        sorted(w.policies.values(), key=lambda p: (p.start_date, p.policy_id)), start=1
    ):
        pol.policy_number = f"{'AU' if pol.product == 'auto' else 'HO'}-{i * 7 + 1_000_003:08d}"


# ================================================================ market
class Market:
    def __init__(self) -> None:
        self.brokers: dict[str, list[str]] = defaultdict(list)  # size -> broker ids
        self.leasing: list[str] = []
        self.fleets: list[str] = []
        self.holdings: list[tuple[str, list[str]]] = []  # (holding id, subsidiaries)
        self.large_garages: list[str] = []
        self.smes: list[str] = []


def build_market(f: Factory) -> Market:
    n = f.cfg.n_claims
    m = Market()
    for size, count in (("large", 4), ("medium", max(6, n // 150)), ("small", max(10, n // 80))):
        for _ in range(count):
            m.brokers[size].append(f.new_broker(size).broker_id)

    # garages: a few large legit ones take a big share of repairs
    for size, count, weight, employees in (
        ("large", 5, 25.0, 40),
        ("medium", max(5, n // 200), 4.0, 10),
        ("small", max(15, n // 60), 1.0, 2),
    ):
        for _ in range(count):
            kind = "garage" if f.rng.random() < 0.7 else "body_shop"
            g = f.new_company(kind, employees=employees + f.rng.randint(-1, 3))
            f.garages.append((g.company_id, weight))
            if size == "large":
                m.large_garages.append(g.company_id)

    for _ in range(max(3, n // 1000)):
        firm = f.new_company("expert_firm", employees=f.rng.randint(5, 30))
        for _ in range(f.rng.randint(2, 6)):
            e = f.new_expert(firm)
            f.experts_pool.append((e.expert_id, f.rng.uniform(0.5, 2.0)))

    m.leasing = [
        f.new_company("leasing", employees=f.rng.randint(80, 400)).company_id for _ in range(3)
    ]
    m.fleets = [
        f.new_company(f.rng.choice(["transport", "construction", "cleaning", "retail"])).company_id
        for _ in range(max(5, n // 300))
    ]

    # benign holding groups: tree-shaped ownership, shared directors, real activity
    for _ in range(max(4, n // 400)):
        holding = f.new_company("holding", employees=f.rng.randint(1, 5))
        subs = []
        for _ in range(f.rng.randint(2, 4)):
            kind = f.rng.choice(["transport", "construction", "retail", "garage", "consulting"])
            sub = f.new_company(kind, employees=f.rng.randint(3, 60))
            f.world.shareholdings.append(
                _share(sub, "company", holding.company_id, f.rng.choice([51.0, 75.0, 100.0]))
            )
            subs.append(sub.company_id)
            if kind == "garage":
                f.garages.append((sub.company_id, 4.0))
        m.holdings.append((holding.company_id, subs))

    # ordinary SMEs; a few are distressed (benign: nothing around them)
    for _ in range(max(20, n // 50)):
        kind = f.rng.choice(
            ["consulting", "retail", "construction", "trading", "cleaning", "transport"]
        )
        if f.rng.random() < 0.08:
            c = f.new_company(
                kind,
                employees=f.rng.randint(0, 3),
                status="in_difficulty",
                equity_eur=-f.rng.randint(5_000, 120_000),
                payment_score=f.rng.randint(5, 30),
            )
        else:
            c = f.new_company(kind)
        m.smes.append(c.company_id)
    return m


def _share(company: Company, holder_kind: str, holder_id: str, pct: float) -> Shareholding:
    return Shareholding(company.company_id, holder_kind, holder_id, pct)


# ================================================================ population
def build_population(f: Factory) -> None:
    # ~2.7 policies per claim over 3 years: ~0.14 claim per policy-year (multi-product book)
    n_households = int(f.cfg.n_claims * 2.5)
    in_buildings = int(n_households * 0.22)
    created = 0
    # apartment buildings, denser in Brussels
    while created < in_buildings:
        region = f.rng.choices(["BXL", "VL", "WAL"], weights=[35, 40, 25])[0]
        n_units = max(4, min(40, int(f.lognormal(8, 0.5))))
        for unit in f.new_building(n_units, f.pick_locality(region)):
            f.new_household(unit)
            created += 1
    while created < n_households:
        f.new_household(f.new_address())
        created += 1
    # flat-shares (colocation / kot): 3-4 unrelated young adults, same box (benign shared address)
    for _ in range(max(5, n_households // 60)):
        addr = f.new_address(
            f.pick_locality(f.rng.choices(["BXL", "VL", "WAL"], weights=[40, 40, 20])[0])
        )
        for _ in range(f.rng.randint(3, 4)):
            lang = f.person_language(addr.locality)
            f.new_person(f.next_id("HH"), addr.address_id, lang, f.adult_birth_date(19, 30))
        f.colocations.append(addr.address_id)

    # ~8 % of households move once during the horizon
    for hid in list(f.world.households):
        if f.rng.random() < 0.08:
            first = f.world.persons[f.world.households[hid][0]]
            old = f.world.addresses[first.address_at(f.cfg.start)]
            region = old.locality.region if f.rng.random() < 0.8 else None
            f.move_household(
                hid, f.rand_date(f.cfg.start, f.cfg.end), f.new_address(f.pick_locality(region))
            )


# ================================================================ policies
def _pick_broker(f: Factory, m: Market) -> str | None:
    channel = f.rng.choices(["large", "medium", "small", "direct"], weights=[40, 25, 20, 15])[0]
    return None if channel == "direct" else f.rng.choice(m.brokers[channel])


def _policy_start(f: Factory) -> date:
    if f.rng.random() < 0.6:  # existing book
        return f.rand_date(date(2012, 1, 1), f.cfg.start - timedelta(days=1))
    return f.rand_date(f.cfg.start, f.cfg.end - timedelta(days=60))


def _maybe_terminate(f: Factory, pol) -> None:
    if f.rng.random() < 0.18:
        lo = max(pol.start_date + timedelta(days=60), f.cfg.start)
        if lo < f.cfg.end:
            reason = f.rng.choices(
                ["customer_request", "non_payment", "insurer_claims"], weights=[75, 20, 5]
            )[0]
            f.terminate(pol, f.rand_date(lo, f.cfg.end), reason)


def build_policies(f: Factory, m: Market) -> None:
    w, cfg = f.world, f.cfg
    for hid in list(w.households):
        if f.rng.random() > 0.80:  # not a customer: may still appear as third party / witness
            continue
        adults = f.adults(hid, cfg.start)
        if not adults:
            continue
        holder = adults[0]
        broker = _pick_broker(f, m)
        if f.rng.random() < 0.85:
            start = _policy_start(f)
            pol = f.new_policy(
                "auto",
                "person",
                holder.person_id,
                start,
                broker_id=broker,
                vehicle_id=f.new_vehicle().vehicle_id,
            )
            _maybe_terminate(f, pol)
            if len(adults) > 1 and f.rng.random() < 0.25:
                pol2 = f.new_policy(
                    "auto",
                    "person",
                    adults[1].person_id,
                    _policy_start(f),
                    broker_id=broker,
                    vehicle_id=f.new_vehicle().vehicle_id,
                )
                _maybe_terminate(f, pol2)
        if f.rng.random() < 0.5:
            start = _policy_start(f)
            addr = holder.address_at(start)
            pol = f.new_policy(
                "home", "person", holder.person_id, start, broker_id=broker, risk_address_id=addr
            )
            move = next((d for d, _ in holder.addresses[1:] if d > start), None)
            if move:  # moved: home policy follows the new address
                f.terminate(pol, move, "customer_request")
                f.new_policy(
                    "home",
                    "person",
                    holder.person_id,
                    move,
                    broker_id=broker,
                    risk_address_id=holder.address_at(move),
                )
            else:
                _maybe_terminate(f, pol)

    # refused applications from prospects who never become customers
    for _ in range(int(len(w.households) * 0.03)):
        p = f.random_person(adult_on=cfg.start)
        f.new_application(
            p,
            f.rand_date(cfg.start, cfg.end),
            f.rng.choice(["auto", "home"]),
            decision="refused",
            decision_reason=f.rng.choice(["risk_profile", "claims_history", "incomplete_file"]),
            broker_id=_pick_broker(f, m),
        )

    # leasing fleets: company-owned cars, successive drivers, same plate (benign multi-claim)
    for _ in range(max(20, int(cfg.n_claims * 0.05))):
        lessor = f.rng.choice(m.leasing)
        start = f.rand_date(date(2020, 1, 1), cfg.end - timedelta(days=200))
        veh = f.new_vehicle(fleet=True, owner_company_id=lessor, since=start)
        pol = f.new_policy(
            "auto",
            "company",
            lessor,
            start,
            vehicle_id=veh.vehicle_id,
            broker_id=f.rng.choice(m.brokers["large"]),
        )
        d = start
        while d < cfg.end:
            pol.drivers.append((d, f.random_person(adult_on=d).person_id))
            d += timedelta(days=f.rng.randint(400, 1100))

    # SME fleets: a handful of employees driving company cars
    for cid in m.fleets:
        employees = [f.random_person(adult_on=cfg.start) for _ in range(f.rng.randint(3, 10))]
        for emp in employees:
            start = _policy_start(f)
            veh = f.new_vehicle(fleet=True, owner_company_id=cid, since=start)
            pol = f.new_policy(
                "auto",
                "company",
                cid,
                start,
                vehicle_id=veh.vehicle_id,
                broker_id=_pick_broker(f, m),
            )
            pol.drivers.append((start, emp.person_id))


# ================================================================ directors / owners
def build_company_people(f: Factory) -> None:
    """Every company gets 1-2 directors and person shareholders (Graydon)."""
    w = f.world
    held = {s.company_id for s in w.shareholdings}
    directed = {d.company_id for d in w.directorships}
    for c in list(w.companies.values()):
        if c.company_id in directed:
            continue
        n_dir = 1 if c.employees < 10 else f.rng.randint(1, 3)
        directors = [
            f.random_person(adult_on=c.founded if c.founded > date(1990, 1, 1) else f.cfg.start)
            for _ in range(n_dir)
        ]
        for p in directors:
            w.directorships.append(
                Directorship(c.company_id, p.person_id, f.rng.choice(DIRECTOR_ROLES), c.founded)
            )
        if c.company_id not in held:
            pct = round(100 / len(directors), 2)
            for p in directors:
                w.shareholdings.append(Shareholding(c.company_id, "person", p.person_id, pct))
    # holding groups: the same family directs holding and subsidiaries (benign overlap)
    for hold in [c for c in w.companies.values() if c.kind == "holding"]:
        subs = [s.company_id for s in w.shareholdings if s.holder_id == hold.company_id]
        family = [d.person_id for d in w.directorships if d.company_id == hold.company_id]
        for sub in subs:
            for pid in family:
                w.directorships.append(
                    Directorship(sub, pid, "administrateur", w.companies[sub].founded)
                )


# ================================================================ RSR background
def build_rsr_background(f: Factory) -> None:
    """RSR also lists people outside our book, and customers with no activity worth noting."""
    w, cfg = f.world, f.cfg
    for _ in range(max(30, cfg.n_claims // 20)):  # strangers
        lang = f.rng.choice(["FR", "NL"])
        first, last = f.names(lang, f.rng.choice("FM"))
        w.rsr.append(
            RsrEntry(
                f.next_id("RSR"),
                None,
                Identity(first, last, f.adult_birth_date(20, 70), None, None),
                f.pick_locality().postcode,
                f.rand_date(date(2015, 1, 1), cfg.end),
                _rsr_reason(f),
            )
        )
    for _ in range(max(5, cfg.n_claims // 200)):  # customers, benign
        p = f.random_person(adult_on=cfg.start)
        w.rsr.append(_rsr_entry(f, p, f.rand_date(date(2015, 1, 1), cfg.end)))


def _rsr_reason(f: Factory) -> str:
    return f.rng.choice(
        ["fraude_sinistre", "fausse_declaration", "non_paiement_prime", "sinistralite_elevee"]
    )


def _rsr_entry(f: Factory, p: Person, on: date) -> RsrEntry:
    addr = f.world.addresses[p.address_at(on)]
    return RsrEntry(
        f.next_id("RSR"), p.person_id, p.identity, addr.locality.postcode, on, _rsr_reason(f)
    )


# ================================================================ honest claims
def build_honest_claims(f: Factory, n: int) -> None:
    cfg, w = f.cfg, f.world
    last_occurrence = cfg.end - timedelta(days=15)
    pols, weights = [], []
    for pol in w.policies.values():
        lo, hi = max(pol.start_date, cfg.start), min(pol.end_date or cfg.end, last_occurrence)
        if hi <= lo:
            continue
        pols.append(pol)
        weights.append((hi - lo).days * (1.0 if pol.product == "auto" else 0.6))
    p = np.array(weights) / sum(weights)
    for idx in f.np.choice(len(pols), size=n, p=p):
        pol = pols[idx]
        lo, hi = max(pol.start_date, cfg.start), min(pol.end_date or cfg.end, last_occurrence)
        f.new_claim(pol, f.seasonal_date(lo, hi, 0.3 if pol.product == "auto" else 0.15))


# ================================================================ benign truth
def record_benign(f: Factory, m: Market) -> None:
    w = f.world
    holders = {p.holder_id for p in w.policies.values() if p.holder_kind == "person"}
    claims_by_policy: dict[str, list[str]] = defaultdict(list)
    for c in w.claims.values():
        claims_by_policy[c.policy_id].append(c.claim_number)

    # apartment buildings with >= 3 policyholders
    units: dict[str, list[str]] = defaultdict(list)
    for a in w.addresses.values():
        if a.building_id:
            units[a.building_id].append(a.address_id)
    by_building: dict[str, list[str]] = defaultdict(list)
    for p in w.persons.values():
        for _, aid in p.addresses:
            b = w.addresses[aid].building_id
            if b and p.person_id in holders and p.person_id not in by_building[b]:
                by_building[b].append(p.person_id)
    for b, persons in by_building.items():
        if len(persons) >= 3:
            addrs = units[b]
            f.record(
                "benign",
                "APARTMENT_BUILDING",
                "repeated_entities",
                f"{len(persons)} policyholders in one building, {len(addrs)} distinct boxes",
                {"address": addrs, "person": persons},
            )

    first_address: dict[str, list[str]] = defaultdict(list)
    for p in w.persons.values():
        first_address[p.addresses[0][1]].append(p.person_id)
    for aid in f.colocations:
        residents = first_address[aid]
        f.record(
            "benign",
            "COLOCATION",
            "repeated_entities",
            f"flat-share: {len(residents)} unrelated young adults at the same address and box",
            {"address": [aid], "person": residents},
        )

    for members in w.households.values():
        if len(members) >= 5 and any(m_ in holders for m_ in members):
            f.record(
                "benign",
                "LARGE_HOUSEHOLD",
                "repeated_entities",
                f"family of {len(members)} at one address",
                {"person": members},
            )

    for lessor in m.leasing:
        vehicles, claims = [], []
        for pol in w.policies.values():
            if pol.holder_id == lessor and len(pol.drivers) >= 2:
                vehicles.append(pol.vehicle_id)
                claims += claims_by_policy[pol.policy_id]
        f.record(
            "benign",
            "LEASING_FLEET",
            "repeated_entities",
            f"{len(vehicles)} leased cars with successive drivers",
            {"company": [lessor], "vehicle": vehicles},
            claims,
        )

    for bid in m.brokers["large"]:
        pols = [p for p in w.policies.values() if p.broker_id == bid]
        claims = [c for p in pols for c in claims_by_policy[p.policy_id]]
        f.record(
            "benign",
            "LARGE_BROKER",
            "network_position",
            f"{len(pols)} policies, {len(claims)} claims, ordinary ratio",
            {"broker": [bid]},
        )
    for gid in m.large_garages:
        n_claims = sum(1 for c in w.claims.values() if c.garage_id == gid)
        f.record(
            "benign",
            "LARGE_GARAGE",
            "network_position",
            f"{n_claims} repairs, legit volume",
            {"company": [gid]},
        )

    for hold, subs in m.holdings:
        f.record(
            "benign",
            "HOLDING_GROUP",
            "company_structure",
            "holding with subsidiaries, shared family directors, tree-shaped ownership",
            {"company": [hold, *subs]},
        )

    involved = {c.garage_id for c in w.claims.values()} | {
        p.holder_id for p in w.policies.values() if p.holder_kind == "company"
    }
    for cid in m.smes:
        c = w.companies[cid]
        if c.status == "in_difficulty" and cid not in involved:
            f.record(
                "benign",
                "DISTRESSED_NO_CLAIMS",
                "company_risk",
                "distressed company, no claim activity",
                {"company": [cid]},
            )

    fraud_persons = {
        pid for r in w.truth if r.kind == "fraud" for pid in r.entity_ids.get("person", [])
    }
    for e in w.rsr:
        if e.person_id and e.person_id not in fraud_persons:
            f.record(
                "benign",
                "RSR_NO_ACTIVITY",
                "network_position",
                "customer listed in RSR, nothing suspicious",
                {"person": [e.person_id]},
            )

    for c in w.claims.values():
        pol = w.policies[c.policy_id]
        if (
            not c.is_fraud
            and pol.start_date >= f.cfg.start
            and (c.occurrence_date - pol.start_date).days <= 30
        ):
            f.record(
                "benign",
                "EARLY_CLAIM_HONEST",
                "timing_roles",
                "honest claim shortly after subscription",
                {"policy": [pol.policy_id]},
                [c.claim_number],
            )
