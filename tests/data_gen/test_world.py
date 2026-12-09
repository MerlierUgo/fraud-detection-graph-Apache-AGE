"""Realism of the golden world: distributions, Belgian geography, claim lifecycle."""

from collections import Counter
from statistics import median

from data_gen import refdata
from data_gen.factory import INCIDENTS
from data_gen.noise import strip_accents


def test_volumes_and_fraud_rate(world):
    cfg = world.cfg
    n = len(world.claims)
    assert abs(n - cfg.n_claims) <= cfg.n_claims * 0.02
    share = sum(c.is_fraud for c in world.claims.values()) / n
    assert 0.5 * cfg.fraud_rate <= share <= 1.6 * cfg.fraud_rate


def test_amounts_are_lognormal_around_rule_medians(world):
    by_type: dict[str, list[float]] = {}
    for c in world.claims.values():
        if not c.is_fraud:
            by_type.setdefault(c.incident_type, []).append(c.amount_claimed)
    for itype, amounts in by_type.items():
        assert len(amounts) >= 30, itype
        assert 0.7 <= median(amounts) / INCIDENTS[itype].median_eur <= 1.35, itype
        assert min(amounts) > 0


def test_fraud_amounts_stay_plausible(world):
    """Fraud must show in the graph structure, not in absurd amounts."""
    honest = sorted(c.amount_claimed for c in world.claims.values() if not c.is_fraud)
    p99 = honest[int(len(honest) * 0.99)]
    fraud = [c.amount_claimed for c in world.claims.values() if c.is_fraud]
    assert max(fraud) <= p99 * 1.5


def test_winter_peak(world):
    months = Counter(c.occurrence_date.month for c in world.claims.values())
    assert months[1] + months[2] + months[12] > 1.15 * (months[6] + months[7] + months[8])


def test_claim_lifecycle(world):
    cfg = world.cfg
    for c in world.claims.values():
        assert cfg.start <= c.occurrence_date <= c.report_date <= cfg.end
        if c.status == "open":
            assert c.amount_paid is None and c.decision_date is None
        else:
            assert c.decision_date and c.decision_date >= c.report_date
            assert 0 <= c.amount_paid <= c.amount_claimed
        pol = world.policies[c.policy_id]
        assert pol.start_date <= c.occurrence_date


def test_claim_numbers_are_chronological_and_do_not_leak_fraud(world):
    claims = sorted(world.claims.values(), key=lambda c: c.claim_number)
    for a, b in zip(claims, claims[1:], strict=False):
        if a.report_date.year == b.report_date.year:
            assert a.report_date <= b.report_date
    ranks = [i / len(claims) for i, c in enumerate(claims) if c.is_fraud]
    assert 0.25 <= sum(ranks) / len(ranks) <= 0.75


def test_addresses_use_real_belgian_localities(world):
    known = {(loc.postcode, loc.locality_fr, loc.locality_nl) for loc in refdata.localities()}
    for a in world.addresses.values():
        loc = a.locality
        assert (loc.postcode, loc.locality_fr, loc.locality_nl) in known


def test_brussels_addresses_are_bilingual(world):
    bxl = [a for a in world.addresses.values() if a.locality.region == "BXL"]
    assert bxl
    assert sum(a.street_fr != a.street_nl for a in bxl) / len(bxl) > 0.95


def test_stg_city_matches_postcode(tables):
    names: dict[str, set[str]] = {}
    for loc in refdata.localities():
        for n in (loc.locality_fr, loc.locality_nl, loc.municipality_fr, loc.municipality_nl):
            if n:
                names.setdefault(loc.postcode, set()).add(strip_accents(n).casefold())
    df = tables["stg.cl_claim_party"]
    for postcode, city in zip(df.postcode, df.city, strict=True):
        assert strip_accents(city).casefold() in names[postcode], (postcode, city)


def test_households_and_ages(world):
    sizes = Counter(len(m) for m in world.households.values())
    assert sizes[1] > 0 and sizes[5] > 0
    for p in world.persons.values():
        assert p.birth_date.year >= 1920


def test_only_real_postcodes(world):
    """bpost special codes (612 = letters to Saint-Nicolas...) are not places."""
    assert all(
        a.locality.postcode.isdigit() and 1000 <= int(a.locality.postcode) <= 9999
        for a in world.addresses.values()
    )
