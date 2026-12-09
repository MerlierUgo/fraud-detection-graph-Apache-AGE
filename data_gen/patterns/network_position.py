"""Family 'network position': cluster around an intermediary / garage, RSR proximity."""

from __future__ import annotations

from datetime import timedelta

from data_gen.factory import Factory
from data_gen.model import ClaimParty, RsrEntry, TruthRecord
from data_gen.patterns._common import (
    add_directors,
    auto_policy,
    clamp_end,
    horizon_date,
    plausible_amount,
)

FAMILY = "network_position"


def intermediary_cluster(f: Factory) -> TruthRecord:
    """A small broker brings 10-18 policies in a few months; ~80 % claim within 8 months, all
    repaired at the same small garage and assessed by the same expert.
    Unlike a large legit broker: small book, abnormal claim ratio, one garage, one expert."""
    broker = f.new_broker("small")
    region = f.world.addresses[f.world.companies[broker.company_id].address_id].locality.region
    garage = f.new_company(
        "garage", employees=f.rng.randint(1, 3), locality=f.pick_locality(region)
    )
    add_directors(f, garage, [f.loner()])
    add_directors(f, f.world.companies[broker.company_id], [f.loner()])
    expert = f.pick_expert()
    window = horizon_date(f, before_end=450)
    persons, policies, claims = [], [], []
    for _ in range(f.rng.randint(10, 18)):
        p = f.loner(f.new_address(f.pick_locality(region)))
        pol = auto_policy(
            f, p, window + timedelta(days=f.rng.randint(0, 150)), broker_id=broker.broker_id
        )
        persons.append(p)
        policies.append(pol)
    for pol in policies:
        if f.rng.random() < 0.8:
            occ = clamp_end(f, pol.start_date + timedelta(days=f.rng.randint(40, 240)))
            claims.append(
                f.new_claim(
                    pol,
                    occ,
                    incident_type="material_damage",
                    amount=plausible_amount(f, "material_damage", 1.4),
                    garage_id=garage.company_id,
                    expert_id=expert,
                    fraud=True,
                ).claim_number
            )
            leave = occ + timedelta(days=f.rng.randint(60, 200))  # cash in, then leave
            if leave < f.cfg.end:
                f.terminate(pol, leave, f.rng.choice(["customer_request", "non_payment"]))
    return f.record(
        "fraud",
        "INTERMEDIARY_CLUSTER",
        FAMILY,
        f"small broker, {len(policies)} policies, {len(claims)} claims, one garage, one expert",
        {
            "broker": [broker.broker_id],
            "company": [garage.company_id, broker.company_id],
            "expert": [expert],
            "person": [p.person_id for p in persons],
        },
        claims,
    )


def rsr_proximity(f: Factory) -> TruthRecord:
    """A person listed in RSR stays out of our policies but shows up 1-2 hops away from
    claims: driving a friend's car, as witness / third party, or living with the insured."""
    r = f.loner()
    f.world.rsr.append(
        RsrEntry(
            f.next_id("RSR"),
            r.person_id,
            r.identity,
            f.world.addresses[r.address_at(f.cfg.start)].locality.postcode,
            f.cfg.start - timedelta(days=f.rng.randint(30, 1500)),
            f.rng.choice(["fraude_sinistre", "fausse_declaration"]),
        )
    )
    persons, claims = [r], []
    for _ in range(f.rng.randint(2, 3)):
        how = f.rng.choice(["driver", "witness", "third_party", "cohabitant"])
        if how == "cohabitant":
            friend = f.loner(f.world.addresses[r.address_at(f.cfg.start)])  # same address
        else:
            friend = f.loner()
        start = horizon_date(f, before_end=200)
        pol = auto_policy(f, friend, start)
        occ = f.rand_date(start + timedelta(days=20), clamp_end(f, start + timedelta(days=400)))
        incident = f.rng.choice(["material_damage", "theft", "bodily_injury"])
        kwargs: dict = {
            "incident_type": incident,
            "amount": plausible_amount(f, incident),
            "fraud": True,
        }
        if how == "driver":
            kwargs["driver"] = r
        elif how == "witness":
            kwargs["witnesses"] = [r]
        elif how == "third_party":
            kwargs["third_party"] = r
            kwargs["incident_type"] = "material_damage"
        c = f.new_claim(pol, occ, **kwargs)
        if how == "witness" and not any(p.role == "witness" for p in c.parties):
            c.parties.append(ClaimParty(r.person_id, "witness"))
        persons.append(friend)
        claims.append(c.claim_number)
    return f.record(
        "fraud",
        "RSR_PROXIMITY",
        FAMILY,
        "RSR-listed person within 2 hops of claims",
        {"person": [p.person_id for p in persons]},
        claims,
    )
