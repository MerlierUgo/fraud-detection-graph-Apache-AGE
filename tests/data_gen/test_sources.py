"""The noisy source extracts: history, noise, no leak of the ground truth."""

import re

import pandas as pd

from data_gen.external import COLUMNS as EXT_COLUMNS
from data_gen.sources import COLUMNS as STG_COLUMNS
from data_gen.sources import KEYS, month_ends

GOLDEN_ID = re.compile(r"^(PER|ADR|VEH|COM|POL|CLM|HH|BRK|EXP|BLD|APP|FRD|TRP)\d{5,6}$")


def test_columns_match_contract(tables):
    for name, cols in {**STG_COLUMNS, **EXT_COLUMNS}.items():
        assert list(tables[name].columns) == cols, name


def test_extract_dates_are_month_ends_in_horizon(world, tables):
    allowed = set(month_ends(world.cfg.start, world.cfg.end))
    for name in STG_COLUMNS:
        assert set(tables[name].extract_date) <= allowed, name


def test_one_row_per_key_and_extract(tables):
    for name, key in KEYS.items():
        assert not tables[name].duplicated([key, "extract_date"]).any(), name


def test_history_exists(tables):
    """Several versions per key: what DV satellites + hash_diff are for."""
    claims = tables["stg.cl_claim"]
    versions = claims.groupby("claim_number").size()
    assert (versions >= 2).mean() > 0.5
    first = claims.sort_values("extract_date").drop_duplicates("claim_number")
    assert (first.status == "open").mean() > 0.3  # opened one month, closed later
    policies = tables["stg.pa_policy"].groupby("policy_number").size()
    assert (policies >= 2).mean() > 0.5  # yearly premium indexation, terminations
    party_versions = tables["stg.pa_party"].groupby("party_id").size()
    assert (party_versions >= 2).any()  # address moves


def test_no_golden_id_leaks_into_sources(tables):
    for name in [*STG_COLUMNS, *EXT_COLUMNS]:
        df = tables[name]
        for col in df.columns:
            values = df[col].dropna()
            if values.empty or not isinstance(values.iloc[0], str):
                continue
            leaked = values[values.str.match(GOLDEN_ID)]
            assert leaked.empty, f"{name}.{col}: {leaked.iloc[0]}"


def test_entity_map_covers_every_person_record(tables):
    em = tables["truth.entity_map"]
    for name, key in (
        ("stg.pa_party", "party_id"),
        ("stg.cl_claim_party", "claim_party_id"),
        ("stg.crm_application", "application_id"),
    ):
        keys = set(tables[name][key])
        mapped = set(em[em.source_table == name].source_key)
        assert keys <= mapped, name


def test_duplicates_and_noise_exist(tables):
    em = tables["truth.entity_map"]
    pa = em[(em.source_table == "stg.pa_party") & (em.entity_type == "person")]
    assert (pa.groupby("golden_id").size() > 1).sum() > 10  # same person, several PA parties
    plates = tables["stg.cl_claim_vehicle"].plate
    assert plates.str.contains("-").any() and (~plates.str.contains("-")).any()
    pa_names = tables["stg.pa_party"].last_name.dropna()
    assert (pa_names == pa_names.str.upper()).all()  # legacy uppercase system


def test_brussels_address_written_in_both_languages(world, tables):
    """'Rue de la Loi' / 'Wetstraat': the same golden address, two spellings."""
    em = tables["truth.entity_map"]
    addr = em[(em.entity_type == "address") & (em.source_table == "stg.cl_claim_party")]
    j = tables["stg.cl_claim_party"].merge(addr, left_on="claim_party_id", right_on="source_key")
    bxl = {a.address_id for a in world.addresses.values() if a.locality.region == "BXL"}
    j = j[j.golden_id.isin(bxl)]
    spellings = j.groupby("golden_id").street.nunique()
    assert (spellings > 1).any()


def test_inconsistent_application_signal(world, tables):
    """REAPPLY_AFTER_REFUSAL: the new application declares 0 prior claims."""
    apps = tables["stg.crm_application"]
    assert (apps.declared_claims_5y == 0).any() and (apps.declared_claims_5y > 0).any()


def test_friss_is_weak_signal(world, tables):
    friss = tables["ext.friss_daily"].merge(tables["truth.claim_label"], on="claim_number")
    fraud, honest = friss[friss.is_fraud].friss_score, friss[~friss.is_fraud].friss_score
    assert fraud.mean() > honest.mean()
    assert (honest > fraud.median()).mean() > 0.05  # overlap: FRISS is not ground truth


def test_truth_tables_consistent(tables):
    labels = tables["truth.claim_label"]
    assert labels.claim_number.is_unique
    assert set(labels.claim_number) == set(tables["stg.cl_claim"].claim_number)
    assert pd.Series(labels.is_fraud).dtype == bool


def test_naive_shared_address_rule_is_not_enough(world, tables):
    """'>= 3 households at the same street + number + box' must also catch benign cases
    (flat-shares, building units whose box was forgotten), not only ADDR_SHARED fraud."""
    from data_gen.noise import strip_accents

    def norm(s):
        return s.fillna("").map(lambda x: strip_accents(str(x)).casefold().strip())

    em = tables["truth.entity_map"]
    frames = []
    for table, key in (("stg.pa_party", "party_id"), ("stg.crm_application", "application_id"),
                       ("stg.cl_claim_party", "claim_party_id")):  # fmt: skip
        m = em[(em.source_table == table) & (em.entity_type == "person")][
            ["source_key", "golden_id"]
        ]
        j = tables[table].merge(m, left_on=key, right_on="source_key")
        j["k"] = norm(j.street) + "|" + norm(j.house_number) + "|" + norm(j.box) + "|" + j.postcode
        frames.append(j[["k", "golden_id"]])
    a = pd.concat(frames).drop_duplicates()
    a["hh"] = a.golden_id.map(lambda p: world.persons[p].household_id)
    hits = a.groupby("k").filter(lambda g: g.hh.nunique() >= 3).groupby("k").golden_id.apply(set)

    def persons_of(*types):
        return {
            p
            for r in world.truth
            if r.pattern_type in types
            for p in r.entity_ids.get("person", [])
        }

    fraud, benign = persons_of("ADDR_SHARED"), persons_of("COLOCATION", "APARTMENT_BUILDING")
    assert any(len(ids & fraud) >= 3 for ids in hits)
    assert any(len(ids & benign) >= 3 for ids in hits)


def test_street_register_covers_every_brussels_street(world, tables):
    """The UrbIS mock lists each bilingual street in both languages (and nothing else)."""
    reg = tables["ext.street_register"]
    listed = set(zip(reg.postcode, reg.street_fr, reg.street_nl, strict=True))
    bilingual = {
        (a.locality.postcode, a.street_fr, a.street_nl)
        for a in world.addresses.values()
        if a.locality.language == "BI"
    }
    assert listed == bilingual
    assert (reg.street_fr != reg.street_nl).mean() > 0.5
