"""Families 'company structure' and 'company risk' (Graydon-visible)."""

from __future__ import annotations

from datetime import timedelta

from data_gen.factory import Factory
from data_gen.model import Company, Shareholding, TruthRecord
from data_gen.patterns._common import (
    add_directors,
    auto_policy,
    clamp_end,
    horizon_date,
    plausible_amount,
)


def _garage_claims(f: Factory, garage: Company, n: int, *, director=None) -> list[str]:
    """n claims of unrelated policyholders all repaired at `garage`; optionally the
    garage's director is the driver of one of them."""
    claims = []
    expert = f.pick_expert()
    for i in range(n):
        p = f.loner()
        start = horizon_date(f, before_end=200)
        pol = auto_policy(f, p, start)
        occ = f.rand_date(start + timedelta(days=20), clamp_end(f, start + timedelta(days=400)))
        c = f.new_claim(
            pol,
            occ,
            incident_type="material_damage",
            amount=plausible_amount(f, "material_damage", 1.4),
            garage_id=garage.company_id,
            expert_id=expert,
            driver=director if (i == 0 and director) else None,
            fraud=True,
        )
        claims.append(c.claim_number)
    return claims


def company_network(f: Factory, *, circular: bool) -> TruthRecord:
    """3-4 companies run by the same 1-2 straw directors. Ownership is a chain
    (A owned by B owned by C) or a cycle (... C owned by A). The garage A of the network
    repairs claims of unrelated policyholders; one director drove in one of them.
    Unlike a holding group: no holding at the top, recent companies, little activity."""
    directors = [f.loner() for _ in range(f.rng.randint(1, 2))]
    founded = f.cfg.start - timedelta(days=f.rng.randint(100, 900))
    garage = f.new_company("garage", employees=f.rng.randint(1, 4), founded=founded)
    others = [
        f.new_company(
            f.rng.choice(["trading", "consulting", "holding"]),
            employees=f.rng.randint(0, 2),
            founded=founded + timedelta(days=f.rng.randint(0, 200)),
        )
        for _ in range(f.rng.randint(2, 3))
    ]
    chain = [garage, *others]
    for c in chain:
        add_directors(f, c, directors, owners=False)
    for owned, owner in zip(chain, chain[1:], strict=False):
        f.world.shareholdings.append(
            Shareholding(
                owned.company_id, "company", owner.company_id, f.rng.choice([60.0, 75.0, 99.0])
            )
        )
    if circular:
        f.world.shareholdings.append(
            Shareholding(
                chain[-1].company_id, "company", garage.company_id, f.rng.choice([51.0, 80.0])
            )
        )
    else:  # the top of the chain is owned by the straw directors
        for d in directors:
            f.world.shareholdings.append(
                Shareholding(
                    chain[-1].company_id, "person", d.person_id, round(100 / len(directors), 2)
                )
            )
    claims = _garage_claims(f, garage, f.rng.randint(4, 6), director=directors[0])
    ptype = "CIRCULAR_OWNERSHIP" if circular else "DIRECTOR_OVERLAP"
    shape = "cycle" if circular else "chain"
    return f.record(
        "fraud",
        ptype,
        "company_structure",
        f"{len(chain)} companies, {len(directors)} shared directors, ownership {shape}",
        {"company": [c.company_id for c in chain], "person": [d.person_id for d in directors]},
        claims,
    )


def company_at_center(f: Factory, *, distressed: bool) -> TruthRecord:
    """A distressed company (negative equity, bad payment score) or a micro-company (founded
    months ago, 0-1 employee) sits at the center of claims: as fleet policyholder of a few
    cars that all claim, or as the garage repairing them."""
    founded = horizon_date(f, before_end=500) - timedelta(days=f.rng.randint(30, 200))
    kind = f.rng.choice(["garage", "transport", "trading"])
    if distressed:
        c = f.new_company(
            kind,
            employees=f.rng.randint(0, 3),
            status="in_difficulty",
            founded=founded - timedelta(days=f.rng.randint(700, 3000)),
            equity_eur=-f.rng.randint(20_000, 250_000),
            payment_score=f.rng.randint(3, 25),
        )
    else:
        c = f.new_company(
            kind,
            employees=f.rng.randint(0, 1),
            founded=founded,
            equity_eur=f.rng.randint(1, 6_000),
            payment_score=f.rng.randint(35, 60),
        )
    add_directors(f, c, [f.loner()])
    if kind == "garage":
        claims = _garage_claims(f, c, f.rng.randint(4, 6))
    else:
        claims = []
        for _ in range(f.rng.randint(3, 5)):
            start = max(founded, f.cfg.start) + timedelta(days=f.rng.randint(10, 120))
            veh = f.new_vehicle(owner_company_id=c.company_id, since=start)
            pol = f.new_policy("auto", "company", c.company_id, start, vehicle_id=veh.vehicle_id)
            pol.drivers.append((start, f.loner().person_id))
            occ = f.rand_date(start + timedelta(days=15), clamp_end(f, start + timedelta(days=300)))
            incident = f.rng.choice(["theft", "fire", "material_damage"])
            claims.append(
                f.new_claim(
                    pol,
                    occ,
                    incident_type=incident,
                    amount=plausible_amount(f, incident),
                    fraud=True,
                ).claim_number
            )
    ptype = "DISTRESSED_COMPANY" if distressed else "MICRO_COMPANY"
    return f.record(
        "fraud",
        ptype,
        "company_risk",
        f"{ptype.lower().replace('_', ' ')} ({kind}) at the center of {len(claims)} claims",
        {"company": [c.company_id]},
        claims,
    )
