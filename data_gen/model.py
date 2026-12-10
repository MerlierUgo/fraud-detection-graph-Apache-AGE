"""The golden (clean, true) world. Source systems will only ever see noisy projections of it."""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from datetime import date

from data_gen.config import GenConfig
from data_gen.refdata import Locality


@dataclass
class Address:
    address_id: str
    street_fr: str
    street_nl: str
    house_number: str
    box: str | None
    locality: Locality
    building_id: str | None = None  # set for units of an apartment building


@dataclass(frozen=True)
class Identity:
    """How a person presents themself in one record. Fraudsters may declare a variant."""

    first_name: str
    last_name: str
    birth_date: date | None
    phone: str | None
    email: str | None


@dataclass
class Person:
    person_id: str
    first_name: str
    last_name: str
    birth_date: date
    gender: str  # F | M
    language: str  # FR | NL
    phone: str
    email: str
    household_id: str
    # (valid_from, address_id), sorted by date. First entry valid since birth.
    addresses: list[tuple[date, str]] = field(default_factory=list)

    @property
    def identity(self) -> Identity:
        return Identity(self.first_name, self.last_name, self.birth_date, self.phone, self.email)

    def address_at(self, d: date) -> str:
        idx = bisect.bisect_right([a[0] for a in self.addresses], d) - 1
        return self.addresses[max(idx, 0)][1]

    def move(self, d: date, address_id: str) -> None:
        self.addresses.append((d, address_id))
        self.addresses.sort(key=lambda a: a[0])


@dataclass
class Company:
    company_id: str
    bce: str  # canonical, 10 digits
    name: str
    legal_form: str
    kind: str  # key of refdata.NACE
    founded: date
    employees: int
    equity_eur: int
    payment_score: int  # Graydon-like 0 (bad) .. 100 (good)
    status: str  # active | in_difficulty | bankrupt
    address_id: str


@dataclass
class Broker:
    broker_id: str
    code: str  # broker code used by the policy system
    fsma_number: str
    company_id: str
    size: str  # large | medium | small


@dataclass
class Expert:
    expert_id: str
    first_name: str
    last_name: str
    company_id: str


@dataclass
class Vehicle:
    vehicle_id: str
    vin: str
    make: str
    model: str
    year: int
    plates: list[tuple[date, str]] = field(default_factory=list)  # plate history
    owner_company_id: str | None = None  # leasing / fleet

    def plate_at(self, d: date) -> str:
        idx = bisect.bisect_right([p[0] for p in self.plates], d) - 1
        return self.plates[max(idx, 0)][1]


@dataclass
class Policy:
    policy_id: str
    policy_number: str
    product: str  # auto | home
    holder_kind: str  # person | company
    holder_id: str
    start_date: date
    end_date: date | None
    termination_reason: (
        str | None
    )  # customer_request | non_payment | insurer_claims | insurer_fraud
    broker_id: str | None  # None = direct channel
    vehicle_id: str | None
    risk_address_id: str | None  # home policies
    annual_premium: float
    holder_identity: Identity | None = None  # override (fraudulent identity variant)
    holder_address_id: str | None = None  # override (address declared at subscription)
    # leasing: successive drivers (valid_from, person_id)
    drivers: list[tuple[date, str]] = field(default_factory=list)

    def active_on(self, d: date) -> bool:
        return self.start_date <= d and (self.end_date is None or d <= self.end_date)

    def driver_at(self, d: date) -> str | None:
        if not self.drivers:
            return None
        idx = bisect.bisect_right([x[0] for x in self.drivers], d) - 1
        return self.drivers[max(idx, 0)][1]


@dataclass
class Application:
    application_id: str
    application_date: date
    decision_date: date
    product: str
    person_id: str
    address_id: str
    vehicle_id: str | None
    broker_id: str | None
    decision: str  # accepted | refused
    decision_reason: str | None
    policy_id: str | None
    identity: Identity | None = None  # override
    # None: the applicant declares their true claim history (computed at projection time).
    # Set to force a lie (e.g. 0 for a fraudster coming back under another identity).
    declared_claims_5y: int | None = None


@dataclass
class ClaimParty:
    person_id: str
    role: str  # insured | driver | third_party | witness | passenger
    vehicle_id: str | None = None
    identity: Identity | None = None  # override
    address_id: str | None = None  # override (declared address)


@dataclass
class Claim:
    claim_id: str
    claim_number: str
    policy_id: str
    incident_type: str
    occurrence_date: date
    report_date: date
    locality: Locality
    amount_claimed: float
    amount_paid: float | None
    severity: str
    status: str  # open | closed | refused (final status at horizon end)
    decision_date: date | None
    garage_id: str | None
    expert_id: str | None
    parties: list[ClaimParty] = field(default_factory=list)
    vehicles: list[tuple[str, str]] = field(default_factory=list)  # (vehicle_id, role)
    is_fraud: bool = False


@dataclass
class Directorship:
    company_id: str
    person_id: str
    role: str  # administrateur | gérant | administrateur délégué
    start_date: date


@dataclass
class Shareholding:
    company_id: str
    holder_kind: str  # person | company
    holder_id: str
    pct: float


@dataclass
class RsrEntry:
    rsr_id: str
    person_id: str | None  # None: someone outside our book
    identity: Identity
    postcode: str
    registration_date: date
    reason: str


@dataclass
class TruthRecord:
    """One injected fraud pattern instance, or one legit trap (a look-alike that is not fraud)."""

    record_id: str
    kind: str  # fraud | trap
    scenario_code: str  # SC01..SC19b, see data_gen/scenario_codes.py
    pattern_type: str
    family: str
    description: str
    entity_ids: dict[str, list[str]]
    claim_ids: list[str]


@dataclass
class World:
    cfg: GenConfig
    addresses: dict[str, Address] = field(default_factory=dict)
    persons: dict[str, Person] = field(default_factory=dict)
    households: dict[str, list[str]] = field(default_factory=dict)
    companies: dict[str, Company] = field(default_factory=dict)
    brokers: dict[str, Broker] = field(default_factory=dict)
    experts: dict[str, Expert] = field(default_factory=dict)
    vehicles: dict[str, Vehicle] = field(default_factory=dict)
    policies: dict[str, Policy] = field(default_factory=dict)
    applications: dict[str, Application] = field(default_factory=dict)
    claims: dict[str, Claim] = field(default_factory=dict)
    directorships: list[Directorship] = field(default_factory=list)
    shareholdings: list[Shareholding] = field(default_factory=list)
    rsr: list[RsrEntry] = field(default_factory=list)
    truth: list[TruthRecord] = field(default_factory=list)
