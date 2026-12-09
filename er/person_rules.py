"""Person matching rules.

Originally the user's exercise (stub-only zone). Written by Claude on the user's explicit
request (2026-12-08), heavily commented so it can be read, criticised and modified.
Walkthrough in French: docs/entity_resolution.md, section 6.

Contract (er/model.py): one pair of standardised mentions in, one Decision out.
    match      the two mentions are merged into one person;
    review     not merged, shown to an analyst;
    non_match  not merged AND the clustering forbids merging them indirectly (cannot-link).

How it works, in three steps:
    1. compare each attribute separately (names, birth date, contacts, address) and turn
       the raw values into a small verdict: EXACT / CLOSE / DIFFERENT / MISSING...;
    2. apply VETO rules first: one strong contradiction (another first name, another birth
       date, another gender) is enough to say non_match, whatever else agrees. This is what
       protects twins, father / son and neighbours;
    3. otherwise, combine the agreements into a decision, from the strongest evidence to the
       weakest. The first rule that applies wins (same style as er/vehicle_rules.py).

Noise the rules must survive (data_gen/noise.py): one keyboard typo in a name, first / last
name swapped, birth date +-1 day / day<->month / year+-1, missing birth date (CLAIMS_SYS),
missing phone, move to another address. Plus the identity a fraudster alters on purpose
(data_gen/patterns/_common.py): compound first name, "Van Damme" -> "Vandamme",
"y" -> "ij", a final "s", shifted birth date, always a new phone and e-mail.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from rapidfuzz.distance import OSA

from er.model import Decision, DecisionLabel, PersonMention


# =============================================================================== step 1
# Per-attribute comparisons. Each returns a small verdict, never a decision: deciding is
# the job of score_pair (steps 2 and 3). Keeping them apart makes every rule readable and
# testable on its own.
class NameCmp(Enum):
    EXACT = "EXACT"  # identical after standardisation
    CLOSE = "CLOSE"  # one typo, or a known spelling variant (Y / IJ, "VAN DAMME")
    COMPOUND = "COMPOUND"  # "JEAN" vs "JEAN PIERRE": one is the start of the other
    MISSING = "MISSING"  # at least one side has no value: no evidence either way
    DIFFERENT = "DIFFERENT"


def _name_key(name: str) -> str:
    """Comparison key for a name: spaces removed, Dutch IJ written as Y.
    * "VAN DAMME" / "VANDAMME", "DE SMET" / "DESMET": same name, different typing habits;
    * "MEYER" / "MEIJER": Y and IJ are the same sound in Dutch and both spellings exist
      for the same family. Without this, the distance is 2 and the typo rule misses it.
    """
    return name.replace(" ", "").replace("IJ", "Y")


def compare_name(x: str | None, y: str | None) -> NameCmp:
    if not x or not y:
        return NameCmp.MISSING
    if x == y:
        return NameCmp.EXACT
    kx, ky = _name_key(x), _name_key(y)
    if kx == ky:
        return NameCmp.CLOSE
    # Compound first name: a fraudster (or a hurried clerk) adds or drops the second part.
    # Compared word by word, so "JEAN" is a prefix of "JEAN PIERRE" but not of "JEANNINE".
    wx, wy = x.split(), y.split()
    shorter, longer = (wx, wy) if len(wx) < len(wy) else (wy, wx)
    if len(shorter) < len(longer) and longer[: len(shorter)] == shorter:
        return NameCmp.COMPOUND
    # One keyboard typo (substitution, deletion, doubled or swapped letters). OSA
    # ("optimal string alignment") counts a transposition "PETERS" -> "PETRES" as ONE
    # edit; plain Levenshtein would count two. The LONGER name must have at least 4
    # letters: the generator never puts a typo in a shorter name ("MAES" -> "MAS" is a
    # typo, "LUC" / "LEA" are two names).
    if max(len(kx), len(ky)) >= 4 and OSA.distance(kx, ky) <= 1:
        return NameCmp.CLOSE
    # Anything else is another name. Note the price: "JANSSEN" / "JANSSENS" (distance 1)
    # are CLOSE although they can be two families; the birth date and the contacts must
    # then do the work (step 3).
    return NameCmp.DIFFERENT


@dataclass(frozen=True)
class NamesCmp:
    first: NameCmp
    last: NameCmp
    swapped: bool  # True when the best alignment is first <-> last

    @property
    def exact(self) -> bool:
        """Both names identical (possibly swapped): the strongest name evidence."""
        return self.first is NameCmp.EXACT and self.last is NameCmp.EXACT


_NAME_COST = {  # lower is better, used to choose between the direct and swapped alignment
    NameCmp.EXACT: 0,
    NameCmp.CLOSE: 1,
    NameCmp.COMPOUND: 1,
    NameCmp.MISSING: 2,
    NameCmp.DIFFERENT: 5,
}


def compare_names(a: PersonMention, b: PersonMention) -> NamesCmp:
    """Compare (first, last) directly AND swapped, keep the better alignment.

    CLAIMS_SYS clerks sometimes type "PEETERS" in the first-name field and "JEAN" in the
    last-name field. Trying both alignments absorbs this noise for free. It is symmetric
    by construction: score_pair(a, b) and score_pair(b, a) see the same two alignments.
    """
    direct = NamesCmp(
        compare_name(a.first_name, b.first_name), compare_name(a.last_name, b.last_name), False
    )
    swapped = NamesCmp(
        compare_name(a.first_name, b.last_name), compare_name(a.last_name, b.first_name), True
    )

    def cost(n: NamesCmp) -> int:
        return _NAME_COST[n.first] + _NAME_COST[n.last]

    # The swapped alignment must be strictly better: for "MARTIN MARTIN" both are equal,
    # and we do not want to report a swap that did not happen.
    return swapped if cost(swapped) < cost(direct) else direct


class DobCmp(Enum):
    EXACT = "EXACT"
    JITTER = "JITTER"  # a typical typing error: +-1 day, day<->month, year +-1
    MISSING = "MISSING"
    DIFFERENT = "DIFFERENT"


def compare_dob(x: date | None, y: date | None) -> DobCmp:
    if x is None or y is None:
        return DobCmp.MISSING
    if x == y:
        return DobCmp.EXACT
    if abs((x - y).days) == 1:  # 03/04 typed 04/04
        return DobCmp.JITTER
    if x.year == y.year and x.day == y.month and x.month == y.day:  # 03/04 typed 04/03
        return DobCmp.JITTER
    if x.month == y.month and x.day == y.day and abs(x.year - y.year) == 1:  # 1980 -> 1981
        return DobCmp.JITTER
    # "One year later" computed as +365 days: across a 29 February it lands one day off
    # (1977-10-29 -> 1978-10-30). Seen in the altered identities of fraudsters.
    if abs((x - y).days) in (364, 365, 366):
        return DobCmp.JITTER
    # Anything else is another birth date. This is the father / son veto: same names,
    # same address, born 20-40 years apart.
    return DobCmp.DIFFERENT


def _same(x: str | None, y: str | None) -> bool:
    """Both sides know the value and it is equal."""
    return bool(x and y and x == y)


def _conflict(x: str | None, y: str | None) -> bool:
    """Both sides know the value and they differ. A missing value is NOT a conflict."""
    return bool(x and y and x != y)


# =========================================================================== steps 2 + 3
def score_pair(a: PersonMention, b: PersonMention) -> Decision:
    names = compare_names(a, b)
    dob = compare_dob(a.birth_date, b.birth_date)

    # Reasons are collected as we go: they are stored in er.person_match and shown to the
    # investigator. A merge nobody can explain cannot be defended in a fraud file.
    reasons: list[str] = []
    if names.swapped:
        reasons.append("NAMES_SWAPPED")
    reasons += [f"FIRST_NAME_{names.first.value}", f"LAST_NAME_{names.last.value}"]
    reasons.append(f"DOB_{dob.value}")

    def decide(score: float, decision: DecisionLabel, *extra: str) -> Decision:
        return Decision(score, decision, (*reasons, *extra))

    # ------------------------------------------------------------------ step 2: vetoes
    # A veto returns non_match: it also becomes a cannot-link in the clustering, so the
    # two mentions can never be joined through a third one (A~C and C~B, but A != B).

    # No name at all on one side: nothing to compare, and a nameless mention must never
    # become the glue between two people.
    if not (a.first_name or a.last_name) or not (b.first_name or b.last_name):
        return decide(0.0, "non_match", "NO_NAME")

    # Another first name = another person. Twins (same birth date, same address, same
    # last name) are stopped here, and so are a husband and wife with the same surname.
    if names.first is NameCmp.DIFFERENT:
        return decide(0.05, "non_match")

    # Another last name = another family: neighbours, two "JEAN" in the same building.
    if names.last is NameCmp.DIFFERENT:
        return decide(0.05, "non_match")

    # Another birth date = another person. The father and the son who share the same
    # first and last name and live at the same address are stopped here.
    if dob is DobCmp.DIFFERENT:
        return decide(0.05, "non_match")

    # Gender is only known by POLICY_ADMIN, but when both sides have it, it is reliable.
    if _conflict(a.gender, b.gender):
        return decide(0.05, "non_match", "GENDER_DIFFERENT")

    # ------------------------------------------------------------------ step 3: evidence
    # From here nothing contradicts: names agree (exactly or within tolerated noise) and
    # birth dates are equal, close or unknown. The question becomes: is there ENOUGH
    # agreement to merge? Names alone are not enough (Belgium has many JEAN PEETERS).
    same_phone = _same(a.phone, b.phone)
    same_email = _same(a.email, b.email)
    same_dwelling = bool(a.address_ids & b.address_ids)  # same box in the same building
    same_building = bool(a.building_ids & b.building_ids)  # e.g. box forgotten on one side
    same_contact = same_phone or same_email
    same_place = same_dwelling or same_building
    # Contacts known on both sides and all different: a weak NEGATIVE signal. People keep
    # their mobile number for years; a different one suggests another person... or a
    # fraudster with a fresh number, which is exactly what an analyst should look at.
    contact_known = bool((a.phone and b.phone) or (a.email and b.email))
    contact_conflict = contact_known and not same_contact

    if same_phone:
        reasons.append("SAME_PHONE")
    if same_email:
        reasons.append("SAME_EMAIL")
    if same_dwelling:
        reasons.append("SAME_DWELLING")
    elif same_building:
        reasons.append("SAME_BUILDING")
    if contact_conflict:
        reasons.append("CONTACT_DIFFERENT")

    # --- birth date identical: the most common case (PA vs CRM, CL with a date)
    if dob is DobCmp.EXACT:
        if same_contact:
            return decide(0.98, "match")  # name + birth date + phone: textbook duplicate
        if same_place:
            # Name + birth date + address. A move does not hurt: each mention carries its
            # whole address history (address_ids), not only the current address.
            return decide(0.95, "match")
        if names.exact and not contact_conflict:
            # Exact full name AND exact birth date, nothing contradicts, nothing confirms
            # (typically a claim party typed after a move, without phone). A collision on
            # full name + full birth date is rare enough to merge.
            return decide(0.85, "match", "NAME_AND_DOB_ONLY")
        # Same birth date but different phone / e-mail and nothing else in common: two
        # people with a common name, or an altered identity. Not ours to decide: review.
        return decide(0.5, "review")

    # --- birth date with a typing error: it needs a confirmation, because a "jitter" can
    # also be a coincidence between two people born on neighbouring days
    if dob is DobCmp.JITTER:
        if same_contact or same_dwelling:
            return decide(0.88, "match")
        if same_building and names.exact and not contact_conflict:
            return decide(0.75, "match")
        return decide(0.4, "review")

    # --- birth date unknown on one side (CLAIMS_SYS witnesses and third parties, RSR...)
    # The father / son trap is most dangerous here: without the birth date, "JEAN PEETERS
    # at this address" can be either. Merge on a personal contact, or on the exact name at
    # the exact dwelling when no contact contradicts.
    if same_contact:
        return decide(0.85, "match")
    if same_dwelling and names.exact and not contact_conflict:
        return decide(0.75, "match")
    if same_place and not contact_conflict:
        return decide(0.5, "review")
    # Name only: a weak review and NOT a non_match, because a non_match would forbid a
    # correct merge found through another mention of the same person.
    return decide(0.2, "review", "NAME_ONLY")
