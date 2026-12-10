"""Family 'repeated entities': shared address, same vehicle across claims, recurring group."""

from __future__ import annotations

from datetime import timedelta

from data_gen.factory import Factory
from data_gen.model import TruthRecord
from data_gen.patterns._common import auto_policy, clamp_end, horizon_date, plausible_amount

FAMILY = "repeated_entities"


def shared_address(f: Factory) -> TruthRecord:
    """5-9 unrelated people register at the same address (same box) and take out policies;
    several of them claim. Unlike an apartment building: one single address, no family link,
    registrations close together in time."""
    addr = f.new_address()
    persons, policies, claims = [], [], []
    base = horizon_date(f, before_end=500)
    for _ in range(f.rng.randint(5, 9)):
        p = f.loner()  # each comes from their own household elsewhere
        moved = base + timedelta(days=f.rng.randint(0, 120))
        p.move(moved, addr.address_id)
        pol = auto_policy(f, p, moved + timedelta(days=f.rng.randint(5, 60)))
        persons.append(p)
        policies.append(pol)
    for pol in f.rng.sample(policies, k=f.rng.randint(3, 4)):
        occ = f.rand_date(
            pol.start_date + timedelta(days=30), clamp_end(f, pol.start_date + timedelta(days=400))
        )
        incident = f.rng.choice(["material_damage", "theft", "material_damage"])
        claims.append(
            f.new_claim(
                pol, occ, incident_type=incident, amount=plausible_amount(f, incident), fraud=True
            ).claim_number
        )
    return f.record(
        "fraud",
        "ADDR_SHARED",
        FAMILY,
        f"{len(persons)} unrelated policyholders registered at the same address",
        {
            "address": [addr.address_id],
            "person": [p.person_id for p in persons],
            "policy": [p.policy_id for p in policies],
        },
        claims,
    )


def vehicle_multi_claim(f: Factory) -> TruthRecord:
    """One car (same VIN) passes between 2-4 unrelated holders, each insuring it and claiming.
    Each owner change gives it a new plate: only the VIN links the claims.
    Unlike a leasing car: owners are private persons, not one leasing company."""
    veh = f.new_vehicle(since=f.cfg.start - timedelta(days=f.rng.randint(300, 2000)))
    holders, policies, claims = [], [], []
    t = horizon_date(f, before_end=1000)
    for i in range(f.rng.randint(3, 4)):
        holder = f.loner()
        if i > 0:
            f.reregister(veh, t)
        pol = auto_policy(f, holder, t, vehicle=veh)
        end = t + timedelta(days=f.rng.randint(120, 240))
        for _ in range(1 if f.rng.random() < 0.6 else 2):
            occ = f.rand_date(t + timedelta(days=20), clamp_end(f, end - timedelta(days=10)))
            incident = f.rng.choice(["material_damage", "theft", "glass_breakage"])
            claims.append(
                f.new_claim(
                    pol,
                    occ,
                    incident_type=incident,
                    amount=plausible_amount(f, incident),
                    fraud=True,
                ).claim_number
            )
        if end < f.cfg.end:
            f.terminate(pol, end, "customer_request")
        holders.append(holder)
        policies.append(pol)
        t = end + timedelta(days=f.rng.randint(5, 40))
    return f.record(
        "fraud",
        "VEHICLE_MULTI_CLAIM",
        FAMILY,
        f"same VIN insured by {len(holders)} unrelated holders, {len(claims)} claims",
        {
            "vehicle": [veh.vehicle_id],
            "person": [h.person_id for h in holders],
            "policy": [p.policy_id for p in policies],
        },
        claims,
    )


def recurring_group(f: Factory) -> TruthRecord:
    """3-5 people keep showing up together (third party, witness, passenger) in claims of
    different, apparently unrelated policyholders."""
    group = [f.loner() for _ in range(f.rng.randint(3, 5))]
    fronts, claims, seen = [], [], set()
    for _ in range(f.rng.randint(3, 5)):
        front = f.loner()
        start = horizon_date(f, before_end=200)
        pol = auto_policy(f, front, start)
        occ = f.rand_date(start + timedelta(days=30), clamp_end(f, start + timedelta(days=500)))
        # a core of 2 is in every claim (roles rotate); others join some of them
        core = f.rng.sample(group[:2], k=2)
        members = core + ([f.rng.choice(group[2:])] if f.rng.random() < 0.6 else [])
        seen.update(m.person_id for m in members)
        incident = f.rng.choice(["material_damage", "bodily_injury"])
        c = f.new_claim(
            pol,
            occ,
            incident_type=incident,
            amount=plausible_amount(f, incident),
            third_party=members[0],
            witnesses=members[1:2],
            passengers=members[2:],
            fraud=True,
        )
        fronts.append(front)
        claims.append(c.claim_number)
    return f.record(
        "fraud",
        "RECURRING_GROUP",
        FAMILY,
        f"group of {len(seen)} people recurring across {len(claims)} claims",
        # only members that really appear in a claim (a peripheral one may never be drawn)
        {
            "person": [p.person_id for p in group if p.person_id in seen]
            + [p.person_id for p in fronts]
        },
        claims,
    )
