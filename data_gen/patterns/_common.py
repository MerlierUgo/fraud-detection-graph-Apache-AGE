"""Helpers shared by fraud patterns. Fraud must stay plausible attribute-wise: it is the
*structure* (who is linked to whom, when) that gives it away, not an absurd amount."""

from __future__ import annotations

from datetime import date, timedelta

from data_gen.factory import INCIDENTS, Factory
from data_gen.model import Company, Directorship, Identity, Person, Policy, Shareholding, Vehicle


def horizon_date(f: Factory, *, after_start: int = 0, before_end: int = 0) -> date:
    return f.rand_date(
        f.cfg.start + timedelta(days=after_start), f.cfg.end - timedelta(days=before_end)
    )


def clamp_end(f: Factory, d: date, margin: int = 15) -> date:
    return min(d, f.cfg.end - timedelta(days=margin))


def any_broker(f: Factory) -> str | None:
    if f.rng.random() < 0.15:
        return None
    return f.rng.choice(list(f.world.brokers))


def auto_policy(
    f: Factory,
    holder: Person,
    start: date,
    *,
    vehicle: Vehicle | None = None,
    broker_id: str | None | bool = False,  # False: pick one
    identity: Identity | None = None,
    holder_address_id: str | None = None,
) -> Policy:
    vehicle = vehicle or f.new_vehicle()
    return f.new_policy(
        "auto",
        "person",
        holder.person_id,
        start,
        broker_id=any_broker(f) if broker_id is False else broker_id,
        vehicle_id=vehicle.vehicle_id,
        identity=identity,
        holder_address_id=holder_address_id,
    )


def plausible_amount(f: Factory, incident: str, uplift: float = 1.3) -> float:
    """A bit above the median, well inside the honest distribution."""
    rule = INCIDENTS[incident]
    return f.lognormal(rule.median_eur * uplift, rule.sigma * 0.5)


def add_directors(
    f: Factory, company: Company, persons: list[Person], *, owners: bool = True
) -> None:
    for p in persons:
        f.world.directorships.append(
            Directorship(company.company_id, p.person_id, "gérant", company.founded)
        )
    if owners:
        pct = round(100 / len(persons), 2)
        for p in persons:
            f.world.shareholdings.append(
                Shareholding(company.company_id, "person", p.person_id, pct)
            )


def identity_variant(f: Factory, p: Person) -> Identity:
    """A deliberately altered identity: what a fraudster declares to slip past a refusal.
    1-2 alterations among: spelling of the name, compound first name, shifted birth date;
    always a fresh phone and e-mail."""
    first, last, bd = p.first_name, p.last_name, p.birth_date
    changes = f.rng.sample(["last", "first", "dob"], k=f.rng.randint(1, 2))
    if "last" in changes:
        variants = [
            last.replace("ae", "a"),
            last.replace("y", "ij"),
            last.replace("é", "e"),
            last.replace("Van ", "Van"),
            last.replace("De ", "De"),
            last + "s",
        ]
        changed = [v for v in variants if v != last]
        last = f.rng.choice(changed) if changed else last[:-1] + "e"
    if "first" in changes:
        first = f.rng.choice(
            [f"{first}-Marie", f"{first}-Pierre", first.split("-")[0][:1] + first[1:].lower()]
        )
    if "dob" in changes:
        if bd.day <= 12 and bd.day != bd.month:
            bd = date(bd.year, bd.day, bd.month)  # day / month swapped
        else:
            bd = bd + timedelta(days=f.rng.choice([-1, 1, 365, -365]))
    return Identity(first, last, bd, f.phone(), f.email(first, last))
