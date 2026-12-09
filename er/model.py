"""The contract between the ER pipeline and the matching rules.

The pipeline (er/resolve.py) standardises mentions and proposes candidate pairs (blocking);
the rules only look at ONE pair at a time and say how likely it is that both mentions
describe the same real-world thing. Rules never touch the database: they are pure
functions, testable pair by pair (tests/er/).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

DecisionLabel = Literal["match", "review", "non_match"]


@dataclass(frozen=True)
class Decision:
    """Outcome of comparing two mentions.

    score     0..1, how confident the rules are that both are the same entity. Used to
              order merges during clustering (strongest evidence first) and stored as the
              confidence of the resulting link.
    decision  match      -> the two mentions are merged into one entity;
              review     -> not merged, kept for an analyst (Streamlit, phase 7);
              non_match  -> not merged, AND the clustering will refuse any merge that would
                            put them in the same entity indirectly (cannot-link).
    reasons   short codes explaining the decision, e.g. ["DOB_EXACT", "LAST_NAME_FUZZY"].
              They are stored and shown to investigators: a decision nobody can explain
              cannot be defended in a fraud file.
    """

    score: float
    decision: DecisionLabel
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"score must be in [0, 1], got {self.score}")
        if self.decision not in ("match", "review", "non_match"):
            raise ValueError(f"unknown decision {self.decision!r}")


@dataclass(frozen=True)
class PersonMention:
    """One person as recorded by one system, already standardised (er.person_mention).

    Names: upper case, no accents, letters and spaces only ("D HONDT", "JEAN PIERRE").
    Any field may be None: CLAIMS_SYS often has no birth date, Graydon / RSR have no
    phone, RSR has only a postcode as address.
    """

    party_hk: str
    key_domain: str  # PA | CL | CRM | GRAYDON_DIR | GRAYDON_SH | RSR
    first_name: str | None
    last_name: str | None
    birth_date: date | None
    gender: str | None = None  # PA only: M | F
    phone: str | None = None  # E.164: +32495504424
    email: str | None = None
    postcode: str | None = None  # current postcode
    # every address / building ever recorded for this mention (history, not only current):
    # a claim party typed in 2023 must be compared with the address valid in 2023
    address_ids: frozenset[str] = field(default_factory=frozenset)
    building_ids: frozenset[str] = field(default_factory=frozenset)
    roles: frozenset[str] = field(default_factory=frozenset)  # CL: insured, witness...


@dataclass(frozen=True)
class VehicleMention:
    vehicle_hk: str
    key_domain: str  # PA | CL | CRM
    plate: str | None  # standardised: 1ABC123
    vin: str | None  # 17 characters or None
    make: str | None
    model: str | None
    # context: policies the mention is attached to (PA policy, accepted CRM application,
    # CL claim of the insured). Not an attribute of the car, but strong evidence.
    policy_hks: frozenset[str] = field(default_factory=frozenset)
