"""YOUR tests: pairs er/person_rules.score_pair must get right (marker `learning`).

Each test is one situation of the real data. Read the failing ones as a to-do list.
Run only these:  uv run pytest tests/er/test_person_rules.py
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from er.model import Decision, PersonMention
from er.person_rules import score_pair

pytestmark = pytest.mark.learning

HOME = frozenset({"addr-home"})
BUILDING = frozenset({"bld-home"})

JEAN = PersonMention(
    party_hk="pa-1",
    key_domain="PA",
    first_name="JEAN",
    last_name="PEETERS",
    birth_date=date(1980, 4, 3),
    gender="M",
    phone="+32495504424",
    email="jean.peeters@mail.be",
    postcode="1030",
    address_ids=HOME,
    building_ids=BUILDING,
)
# the same man as typed by a claims handler: no email, no gender
JEAN_CL = replace(JEAN, party_hk="cl-1", key_domain="CL", email=None, gender=None)


def decide(a: PersonMention, b: PersonMention) -> Decision:
    d = score_pair(a, b)
    assert isinstance(d, Decision)
    assert d.reasons, "every decision must say why (reasons)"
    return d


# ------------------------------------------------------------------ must match
def test_identical_records_match():
    assert decide(JEAN, JEAN_CL).decision == "match"


def test_one_typo_in_last_name():
    assert decide(JEAN, replace(JEAN_CL, last_name="PETERS")).decision == "match"


def test_first_and_last_name_swapped():
    swapped = replace(JEAN_CL, first_name="PEETERS", last_name="JEAN")
    assert decide(JEAN, swapped).decision == "match"


@pytest.mark.parametrize(
    "dob",
    [date(1980, 4, 4), date(1980, 3, 4), date(1981, 4, 3)],
    ids=["+1 day", "day<->month", "year+1"],
)
def test_birth_date_jitter_with_same_phone(dob):
    assert decide(JEAN, replace(JEAN_CL, birth_date=dob)).decision == "match"


def test_moved_but_same_phone_and_birth_date():
    moved = replace(JEAN_CL, address_ids=frozenset({"elsewhere"}), building_ids=frozenset({"b2"}),
                    postcode="4000")  # fmt: skip
    assert decide(JEAN, moved).decision == "match"


def test_missing_birth_date_same_dwelling_is_not_rejected():
    """A witness typed without birth date, living at the same dwelling: at least review."""
    witness = replace(JEAN_CL, birth_date=None, phone=None)
    assert decide(JEAN, witness).decision in ("match", "review")


# ------------------------------------------------------------- must NOT match
def test_twins_are_two_people():
    sister = replace(JEAN_CL, first_name="MARIE", gender="F", phone=None)
    assert decide(JEAN, sister).decision == "non_match"


def test_father_and_son_with_the_same_name():
    son = replace(JEAN_CL, birth_date=date(2006, 9, 12), phone=None)
    assert decide(JEAN, son).decision == "non_match"


def test_common_name_same_birth_date_nothing_else():
    other = PersonMention(
        party_hk="crm-9", key_domain="CRM", first_name="JEAN", last_name="PEETERS",
        birth_date=date(1980, 4, 3), postcode="9000", phone="+32470000000",
        email="jp@other.be", address_ids=frozenset({"gent"}), building_ids=frozenset({"gent-b"}),
    )  # fmt: skip
    assert decide(JEAN, other).decision != "match"


def test_neighbours_in_the_same_building():
    neighbour = replace(
        JEAN_CL, first_name="SOPHIE", last_name="MAES", birth_date=date(1975, 1, 9),
        phone=None, address_ids=frozenset({"addr-3rd-floor"}),
    )  # fmt: skip
    assert decide(JEAN, neighbour).decision == "non_match"


# ----------------------------------------------------------------- contract
def test_score_and_decision_are_consistent():
    match = decide(JEAN, JEAN_CL)
    non = decide(JEAN, replace(JEAN_CL, first_name="SOPHIE", last_name="MAES", phone=None,
                               birth_date=date(1975, 1, 9)))  # fmt: skip
    assert match.score > non.score


def test_symmetric():
    for other in (
        JEAN_CL,
        replace(JEAN_CL, last_name="PETERS"),
        replace(JEAN_CL, first_name="MARIE"),
    ):
        assert decide(JEAN, other).decision == decide(other, JEAN).decision
