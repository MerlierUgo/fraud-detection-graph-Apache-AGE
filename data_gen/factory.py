"""Creation helpers shared by the base world, the benign look-alikes and the fraud patterns.

Every random draw goes through `self.rng` (random.Random) or `self.np` (numpy Generator),
both seeded from the config: same seed => same world. Never iterate over a `set` here
(string hashing is randomised per process) — use lists / dicts (insertion-ordered).
"""

from __future__ import annotations

import math
import random
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from faker import Faker

from data_gen import ids, refdata
from data_gen.config import GenConfig
from data_gen.model import (
    Address,
    Application,
    Broker,
    Claim,
    ClaimParty,
    Company,
    Expert,
    Identity,
    Person,
    Policy,
    TruthRecord,
    Vehicle,
    World,
)
from data_gen.refdata import Locality
from data_gen.scenario_codes import scenario_of


# ---------------------------------------------------------------- claim rules
@dataclass(frozen=True)
class IncidentRule:
    median_eur: float  # log-normal median of the claimed amount
    sigma: float  # log-normal shape
    delay_median_days: float  # occurrence -> report
    garage_share: float  # share of auto claims repaired in a garage


INCIDENTS: dict[str, IncidentRule] = {
    "material_damage": IncidentRule(2_200, 0.75, 3, 0.90),
    "bodily_injury": IncidentRule(8_500, 1.00, 10, 0.60),
    "theft": IncidentRule(6_500, 0.90, 1, 0.0),
    "glass_breakage": IncidentRule(550, 0.35, 4, 0.95),
    "fire": IncidentRule(14_000, 1.10, 2, 0.0),
}
PRODUCT_INCIDENTS: dict[str, dict[str, float]] = {
    "auto": {
        "material_damage": 0.55,
        "glass_breakage": 0.22,
        "bodily_injury": 0.10,
        "theft": 0.10,
        "fire": 0.03,
    },
    "home": {"material_damage": 0.55, "theft": 0.20, "fire": 0.10, "glass_breakage": 0.15},
}
SEASONALITY = {"auto": 0.30, "home": 0.15}  # amplitude of the winter peak
REFUSAL_RATE = 0.06
HANDLING_MEDIAN_DAYS = 40


def ascii_fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


class Factory:
    def __init__(self, cfg: GenConfig) -> None:
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.np = np.random.default_rng(cfg.seed)
        self.fake = {"FR": Faker("fr_BE"), "NL": Faker("nl_BE")}
        for i, f in enumerate(self.fake.values()):
            f.seed_instance(cfg.seed * 10 + i)
        self.world = World(cfg)
        self._counters: dict[str, int] = defaultdict(int)
        self.person_ids: list[str] = []  # for uniform sampling
        self.policies_by_holder: dict[str, list[str]] = defaultdict(list)
        self.garages: list[tuple[str, float]] = []  # (company_id, weight)
        self.experts_pool: list[tuple[str, float]] = []
        self.application_of_policy: dict[str, Application] = {}
        self._garage_weights: dict[tuple, tuple[list[str], list[float]]] = {}
        self._names: dict[tuple[str, str], tuple[list[str], list[float]]] = {}
        self.colocations: list[str] = []  # address ids shared by unrelated young adults

    # ------------------------------------------------------------ ids & dates
    def next_id(self, prefix: str, width: int = 6) -> str:
        self._counters[prefix] += 1
        return f"{prefix}{self._counters[prefix]:0{width}d}"

    def rand_date(self, lo: date, hi: date) -> date:
        if hi <= lo:
            return lo
        return lo + timedelta(days=self.rng.randint(0, (hi - lo).days))

    def seasonal_date(self, lo: date, hi: date, amplitude: float) -> date:
        """Uniform date in [lo, hi] reweighted by a winter peak (rejection sampling)."""
        while True:
            d = self.rand_date(lo, hi)
            w = 1 + amplitude * math.cos(2 * math.pi * (d.month - 1) / 12)
            if self.rng.random() * (1 + amplitude) <= w:
                return d

    def lognormal(self, median: float, sigma: float) -> float:
        return float(self.np.lognormal(math.log(median), sigma))

    # ------------------------------------------------------------ geography
    def pick_locality(self, region: str | None = None) -> Locality:
        if region is None:
            region = self.rng.choices(
                list(refdata.REGION_WEIGHTS), weights=list(refdata.REGION_WEIGHTS.values())
            )[0]
        return self.rng.choice(refdata.localities_by_region()[region])

    def new_address(
        self,
        locality: Locality | None = None,
        *,
        street: tuple[str, str] | None = None,
        house_number: str | None = None,
        box: str | None = None,
        building_id: str | None = None,
    ) -> Address:
        locality = locality or self.pick_locality()
        street_fr, street_nl = street or refdata.make_street(self.rng, locality)
        if house_number is None:
            house_number = str(int(self.np.lognormal(math.log(25), 0.9)) + 1)
            if self.rng.random() < 0.05:
                house_number += self.rng.choice("ABC")
        addr = Address(
            address_id=self.next_id("ADR"),
            street_fr=street_fr,
            street_nl=street_nl,
            house_number=house_number,
            box=box,
            locality=locality,
            building_id=building_id,
        )
        self.world.addresses[addr.address_id] = addr
        return addr

    def new_building(self, n_units: int, locality: Locality | None = None) -> list[Address]:
        """Apartment building: same street and number, one box per unit (benign shared address)."""
        locality = locality or self.pick_locality()
        street = refdata.make_street(self.rng, locality)
        number = str(self.rng.randint(1, 250))
        building_id = self.next_id("BLD")
        units = []
        for i in range(n_units):
            floor, door = divmod(i, 3)  # 3 flats per floor: boxes 01 02 03 11 12 13 ...
            box = f"{floor}{door + 1}"
            units.append(
                self.new_address(
                    locality, street=street, house_number=number, box=box, building_id=building_id
                )
            )
        return units

    # ------------------------------------------------------------ people
    def phone(self) -> str:
        return f"04{self.rng.randint(70, 99)}{self.rng.randint(0, 999_999):06d}"

    def email(self, first: str, last: str) -> str:
        f, la = (
            ascii_fold(first).lower().replace(" ", ""),
            ascii_fold(last).lower().replace(" ", ""),
        )
        pattern = self.rng.choice(["{f}.{l}", "{f}{l}", "{f}_{l}{n}", "{fi}{l}{n}"])
        local = pattern.format(f=f, l=la, fi=f[:1], n=self.rng.randint(1, 99))
        return f"{local}@{self.rng.choice(refdata.EMAIL_DOMAINS)}"

    def person_language(self, locality: Locality) -> str:
        if locality.language == "BI":
            return "FR" if self.rng.random() < refdata.BXL_FR_SHARE else "NL"
        return locality.language

    def names(self, lang: str, gender: str) -> tuple[str, str]:
        """Faker's Belgian name lists and frequencies, sampled with our own RNG (10x faster
        than Faker's per-call weighted draw)."""
        attr = "first_names_female" if gender == "F" else "first_names_male"
        firsts = self._name_table(lang, attr)
        lasts = self._name_table(lang, "last_names")
        first = self.rng.choices(firsts[0], cum_weights=firsts[1])[0]
        return first, self.rng.choices(lasts[0], cum_weights=lasts[1])[0]

    def _name_table(self, lang: str, attr: str) -> tuple[list[str], list[float]]:
        key = (lang, attr)
        if key not in self._names:
            provider = next(p for p in self.fake[lang].providers if "person" in type(p).__module__)
            table = getattr(provider, attr)  # OrderedDict name -> frequency
            names, total, cum = list(table), 0.0, []
            for n in names:
                total += table[n]
                cum.append(total)
            self._names[key] = (names, cum)
        return self._names[key]

    def new_person(
        self,
        household_id: str,
        address_id: str,
        lang: str,
        birth_date: date,
        *,
        gender: str | None = None,
        last_name: str | None = None,
        first_name: str | None = None,
    ) -> Person:
        gender = gender or self.rng.choice("FM")
        first, last = self.names(lang, gender)
        first, last = first_name or first, last_name or last
        p = Person(
            person_id=self.next_id("PER"),
            first_name=first,
            last_name=last,
            birth_date=birth_date,
            gender=gender,
            language=lang,
            phone=self.phone(),
            email=self.email(first, last),
            household_id=household_id,
            addresses=[(birth_date, address_id)],
        )
        self.world.persons[p.person_id] = p
        self.world.households.setdefault(household_id, []).append(p.person_id)
        self.person_ids.append(p.person_id)
        return p

    def adult_birth_date(self, min_age: int = 20, max_age: int = 80) -> date:
        ref = self.cfg.start
        return self.rand_date(date(ref.year - max_age, 1, 1), date(ref.year - min_age, 12, 31))

    def new_household(self, address: Address, size: int | None = None) -> list[Person]:
        size = size or self.rng.choices([1, 2, 3, 4, 5], weights=[33, 32, 15, 13, 7])[0]
        lang = self.person_language(address.locality)
        hid = self.next_id("HH")
        first = self.new_person(hid, address.address_id, lang, self.adult_birth_date(22, 80))
        members = [first]
        if size >= 2 and self.rng.random() < 0.9:
            partner_bd = first.birth_date + timedelta(days=self.rng.randint(-2500, 2500))
            members.append(
                self.new_person(
                    hid,
                    address.address_id,
                    lang,
                    partner_bd,
                    gender="F" if first.gender == "M" else "M",
                    # Belgian partners usually keep their own name
                    last_name=first.last_name if self.rng.random() < 0.2 else None,
                )
            )
        while len(members) < size:
            parent = members[0]
            lo = parent.birth_date + timedelta(days=365 * 22)
            hi = min(parent.birth_date + timedelta(days=365 * 42), self.cfg.end)
            members.append(
                self.new_person(
                    hid,
                    address.address_id,
                    lang,
                    self.rand_date(lo, hi),
                    last_name=parent.last_name,
                )
            )
        return members

    def adults(self, household_id: str, on: date) -> list[Person]:
        return [
            self.world.persons[pid]
            for pid in self.world.households[household_id]
            if (on - self.world.persons[pid].birth_date).days >= 18 * 365
        ]

    def move_household(self, household_id: str, on: date, address: Address) -> None:
        for pid in self.world.households[household_id]:
            self.world.persons[pid].move(on, address.address_id)

    def loner(self, address: Address | None = None, *, lang: str | None = None) -> Person:
        """A single adult in their own household (fraud ring members, third parties...)."""
        address = address or self.new_address()
        lang = lang or self.person_language(address.locality)
        return self.new_person(
            self.next_id("HH"), address.address_id, lang, self.adult_birth_date(20, 65)
        )

    def random_person(
        self, *, exclude_household: str | None = None, adult_on: date | None = None
    ) -> Person:
        while True:
            p = self.world.persons[self.rng.choice(self.person_ids)]
            if p.household_id == exclude_household:
                continue
            if adult_on and (adult_on - p.birth_date).days < 18 * 365:
                continue
            return p

    # ------------------------------------------------------------ companies
    def company_name(self, kind: str, lang: str) -> str:
        word = self.rng.choice(refdata.COMPANY_WORDS[kind])
        fk = self.fake[lang]
        base = self.rng.choice(
            [fk.last_name(), fk.last_name(), fk.city_suffix() if lang == "NL" else "Central"]
        )
        return f"{word} {base}" if self.rng.random() < 0.6 else f"{base} {word}"

    def new_company(
        self,
        kind: str,
        *,
        locality: Locality | None = None,
        founded: date | None = None,
        employees: int | None = None,
        status: str = "active",
        equity_eur: int | None = None,
        payment_score: int | None = None,
        address: Address | None = None,
    ) -> Company:
        address = address or self.new_address(locality)
        lang = "NL" if address.locality.language == "NL" else "FR"
        legal_form = self.rng.choices(refdata.LEGAL_FORMS, weights=[60, 25, 5, 5, 5])[0]
        if lang == "NL":
            legal_form = refdata.LEGAL_FORMS_NL[legal_form]
        employees = employees if employees is not None else int(self.np.lognormal(math.log(6), 1.1))
        c = Company(
            company_id=self.next_id("COM"),
            bce=ids.make_bce(self.rng),
            name=self.company_name(kind, lang),
            legal_form=legal_form,
            kind=kind,
            founded=founded or self.rand_date(date(1975, 1, 1), date(2021, 12, 31)),
            employees=employees,
            equity_eur=equity_eur
            if equity_eur is not None
            else int(self.np.lognormal(math.log(80_000 * (1 + employees) ** 0.7), 0.8)),
            payment_score=payment_score
            if payment_score is not None
            else int(min(100, max(30, self.np.normal(75, 12)))),
            status=status,
            address_id=address.address_id,
        )
        self.world.companies[c.company_id] = c
        return c

    def new_broker(self, size: str) -> Broker:
        employees = {"large": 120, "medium": 12, "small": 2}[size]
        company = self.new_company("broker", employees=employees)
        b = Broker(
            broker_id=self.next_id("BRK"),
            code=f"BR{self.rng.randint(10_000, 99_999)}",
            fsma_number=f"{self.rng.randint(10_000, 119_999)}",
            company_id=company.company_id,
            size=size,
        )
        self.world.brokers[b.broker_id] = b
        return b

    def new_expert(self, company: Company) -> Expert:
        lang = "NL" if self.world.addresses[company.address_id].locality.language == "NL" else "FR"
        first, last = self.names(lang, self.rng.choice("FM"))
        e = Expert(self.next_id("EXP"), first, last, company.company_id)
        self.world.experts[e.expert_id] = e
        return e

    def pick_garage(self, near: Locality | None = None) -> str:
        """Weighted by garage size; garages of the same region are 6x more likely."""
        region = near.region if near is not None else None
        key = (region, len(self.garages))  # garages are only ever appended
        if key not in self._garage_weights:
            weights = []
            for cid, w in self.garages:
                loc = self.world.addresses[self.world.companies[cid].address_id].locality
                weights.append(w * (6 if loc.region == region else 1))
            self._garage_weights[key] = ([g[0] for g in self.garages], weights)
        ids_, weights = self._garage_weights[key]
        return self.rng.choices(ids_, weights=weights)[0]

    def pick_expert(self) -> str:
        return self.rng.choices(
            [e[0] for e in self.experts_pool], weights=[e[1] for e in self.experts_pool]
        )[0]

    # ------------------------------------------------------------ vehicles
    def new_vehicle(
        self, *, fleet: bool = False, owner_company_id: str | None = None, since: date | None = None
    ) -> Vehicle:
        make, model, wmi, w_private, w_lease = self.rng.choices(
            refdata.VEHICLES, weights=[v[4] if fleet else v[3] for v in refdata.VEHICLES]
        )[0]
        year = self.rng.randint(2020, 2025) if fleet else self.rng.randint(2006, 2025)
        year = min(year, self.cfg.end.year)
        first_reg = since or date(year, self.rng.randint(1, 12), 1)
        v = Vehicle(
            vehicle_id=self.next_id("VEH"),
            vin=ids.make_vin(self.rng, wmi, year),
            make=make,
            model=model,
            year=year,
            plates=[(first_reg, ids.make_plate(self.rng, first_reg.year))],
            owner_company_id=owner_company_id,
        )
        self.world.vehicles[v.vehicle_id] = v
        return v

    def reregister(self, vehicle: Vehicle, on: date) -> str:
        """Vehicle changes owner: in Belgium it gets the new owner's plate."""
        plate = ids.make_plate(self.rng, on.year)
        vehicle.plates.append((on, plate))
        vehicle.plates.sort(key=lambda p: p[0])
        return plate

    # ------------------------------------------------------------ contracts
    def premium(self, product: str) -> float:
        median = 650 if product == "auto" else 320
        return round(self.lognormal(median, 0.3), 2)

    def new_policy(
        self,
        product: str,
        holder_kind: str,
        holder_id: str,
        start: date,
        *,
        broker_id: str | None = None,
        vehicle_id: str | None = None,
        risk_address_id: str | None = None,
        end: date | None = None,
        termination_reason: str | None = None,
        identity: Identity | None = None,
        holder_address_id: str | None = None,
        with_application: bool = True,
    ) -> Policy:
        prefix = "AU" if product == "auto" else "HO"
        pol = Policy(
            policy_id=self.next_id("POL"),
            policy_number=f"{prefix}-{self.rng.randint(1, 9)}{self._counters['POL']:07d}",
            product=product,
            holder_kind=holder_kind,
            holder_id=holder_id,
            start_date=start,
            end_date=end,
            termination_reason=termination_reason,
            broker_id=broker_id,
            vehicle_id=vehicle_id,
            risk_address_id=risk_address_id,
            annual_premium=self.premium(product),
            holder_identity=identity,
            holder_address_id=holder_address_id,
        )
        self.world.policies[pol.policy_id] = pol
        self.policies_by_holder[holder_id].append(pol.policy_id)
        # Policies starting in the horizon come through the CRM application flow.
        if with_application and holder_kind == "person" and start >= self.cfg.start:
            app_date = start - timedelta(days=self.rng.randint(1, 20))
            person = self.world.persons[holder_id]
            self.new_application(
                person,
                app_date,
                product,
                decision="accepted",
                broker_id=broker_id,
                vehicle_id=vehicle_id,
                identity=identity,
                address_id=holder_address_id or person.address_at(app_date),
                policy_id=pol.policy_id,
                decision_date=min(app_date + timedelta(days=self.rng.randint(0, 3)), start),
            )
        return pol

    def new_application(
        self,
        person: Person,
        on: date,
        product: str,
        *,
        decision: str,
        decision_reason: str | None = None,
        broker_id: str | None = None,
        vehicle_id: str | None = None,
        identity: Identity | None = None,
        address_id: str | None = None,
        policy_id: str | None = None,
        decision_date: date | None = None,
    ) -> Application:
        app = Application(
            application_id=self.next_id("APP"),
            application_date=on,
            decision_date=decision_date or on + timedelta(days=self.rng.randint(0, 10)),
            product=product,
            person_id=person.person_id,
            address_id=address_id or person.address_at(on),
            vehicle_id=vehicle_id,
            broker_id=broker_id,
            decision=decision,
            decision_reason=decision_reason,
            policy_id=policy_id,
            identity=identity,
        )
        self.world.applications[app.application_id] = app
        if policy_id:
            self.application_of_policy[policy_id] = app
        return app

    def terminate(self, policy: Policy, on: date, reason: str) -> None:
        policy.end_date = on
        policy.termination_reason = reason

    # ------------------------------------------------------------ claims
    def holder_locality(self, policy: Policy, on: date) -> Locality:
        if policy.risk_address_id:
            return self.world.addresses[policy.risk_address_id].locality
        if policy.holder_kind == "person":
            aid = policy.holder_address_id or self.world.persons[policy.holder_id].address_at(on)
        else:
            aid = self.world.companies[policy.holder_id].address_id
        return self.world.addresses[aid].locality

    def third_party_vehicle(self, person: Person, on: date) -> str:
        for pid in self.policies_by_holder.get(person.person_id, []):
            pol = self.world.policies[pid]
            if pol.product == "auto" and pol.vehicle_id and pol.active_on(on):
                return pol.vehicle_id
        return self.new_vehicle().vehicle_id  # insured elsewhere: only known by our claims system

    def default_driver(self, policy: Policy, on: date) -> Person | None:
        if policy.product != "auto":
            return None
        if policy.drivers:
            return self.world.persons[policy.driver_at(on)]
        if policy.holder_kind != "person":
            return None
        holder = self.world.persons[policy.holder_id]
        others = [
            p for p in self.adults(holder.household_id, on) if p.person_id != holder.person_id
        ]
        if others and self.rng.random() < 0.25:
            return self.rng.choice(others)
        return holder

    def new_claim(
        self,
        policy: Policy,
        occurrence: date,
        *,
        incident_type: str | None = None,
        amount: float | None = None,
        report_delay_days: int | None = None,
        driver: Person | None = None,
        third_party: Person | None | bool = None,  # None: random by incident, False: none
        witnesses: list[Person] | None = None,
        passengers: list[Person] | None = None,
        extra_parties: list[ClaimParty] | None = None,
        garage_id: str | None | bool = None,  # None: by rule, False: none
        expert_id: str | None | bool = None,
        fraud: bool = False,
    ) -> Claim:
        cfg, w = self.cfg, self.world
        incident_type = (
            incident_type
            or self.rng.choices(
                list(PRODUCT_INCIDENTS[policy.product]),
                weights=list(PRODUCT_INCIDENTS[policy.product].values()),
            )[0]
        )
        rule = INCIDENTS[incident_type]
        amount = round(
            amount if amount is not None else self.lognormal(rule.median_eur, rule.sigma), 2
        )
        if report_delay_days is None:
            report_delay_days = int(self.lognormal(rule.delay_median_days, 1.0))
        report = min(occurrence + timedelta(days=min(report_delay_days, 180)), cfg.end)

        # decision at horizon end
        decision = report + timedelta(days=int(self.lognormal(HANDLING_MEDIAN_DAYS, 0.8)) + 1)
        if decision > cfg.end:
            status, paid, decision_date = "open", None, None
        elif self.rng.random() < REFUSAL_RATE:
            status, paid, decision_date = "refused", 0.0, decision
        else:
            status, decision_date = "closed", decision
            paid = round(amount * self.rng.uniform(0.65, 1.0), 2)

        if incident_type == "bodily_injury":
            severity = "high" if amount > 20_000 else "medium"
        else:
            severity = "low" if amount < 1_500 else "medium" if amount < 10_000 else "high"

        home = self.holder_locality(policy, occurrence)
        if policy.product == "home" or self.rng.random() < 0.55:
            locality = home
        else:
            locality = self.pick_locality(home.region)

        claim = Claim(
            claim_id=self.next_id("CLM"),
            claim_number=f"CL-{report.year}-{self._counters['CLM']:06d}",
            policy_id=policy.policy_id,
            incident_type=incident_type,
            occurrence_date=occurrence,
            report_date=report,
            locality=locality,
            amount_claimed=amount,
            amount_paid=paid,
            severity=severity,
            status=status,
            decision_date=decision_date,
            garage_id=None,
            expert_id=None,
            is_fraud=fraud,
        )

        # --- parties
        holder_person = w.persons[policy.holder_id] if policy.holder_kind == "person" else None
        if holder_person:
            claim.parties.append(
                ClaimParty(
                    holder_person.person_id,
                    "insured",
                    identity=policy.holder_identity,
                    address_id=policy.holder_address_id,
                )
            )
        if policy.product == "auto":
            driver = driver or self.default_driver(policy, occurrence)
            if driver:
                claim.parties.append(
                    ClaimParty(driver.person_id, "driver", vehicle_id=policy.vehicle_id)
                )
            claim.vehicles.append((policy.vehicle_id, "insured"))
            if third_party is None and incident_type in ("material_damage", "bodily_injury"):
                third_party = (
                    self.random_person(
                        exclude_household=holder_person.household_id if holder_person else None,
                        adult_on=occurrence,
                    )
                    if self.rng.random() < 0.55
                    else False
                )
            if third_party:
                tp_vehicle = self.third_party_vehicle(third_party, occurrence)
                claim.parties.append(
                    ClaimParty(third_party.person_id, "third_party", vehicle_id=tp_vehicle)
                )
                claim.vehicles.append((tp_vehicle, "third_party"))
            if passengers is None and incident_type == "bodily_injury" and driver:
                others = [p for p in w.households[driver.household_id] if p != driver.person_id]
                passengers = [w.persons[p] for p in others[: self.rng.randint(0, 2)]]
        for p in passengers or []:
            claim.parties.append(ClaimParty(p.person_id, "passenger"))
        if witnesses is None and self.rng.random() < 0.12:
            witnesses = [self.random_person(adult_on=occurrence)]
        for p in witnesses or []:
            claim.parties.append(ClaimParty(p.person_id, "witness"))
        claim.parties.extend(extra_parties or [])

        # --- garage / expert
        if garage_id is None and policy.product == "auto" and self.rng.random() < rule.garage_share:
            garage_id = self.pick_garage(locality)
        claim.garage_id = garage_id or None
        if expert_id is None and (amount > 2_500 or incident_type == "bodily_injury"):
            expert_id = self.pick_expert()
        claim.expert_id = expert_id or None

        w.claims[claim.claim_id] = claim
        return claim

    # ------------------------------------------------------------ truth
    def record(
        self,
        kind: str,
        pattern_type: str,
        family: str,
        description: str,
        entity_ids: dict[str, list[str]],
        claim_ids: list[str] | None = None,
    ) -> TruthRecord:
        rec = TruthRecord(
            record_id=self.next_id("FRD" if kind == "fraud" else "TRP", 5),
            kind=kind,
            scenario_code=scenario_of(kind, pattern_type),
            pattern_type=pattern_type,
            family=family,
            description=description,
            entity_ids={k: list(v) for k, v in entity_ids.items() if v},
            claim_ids=list(claim_ids or []),
        )
        self.world.truth.append(rec)
        return rec
