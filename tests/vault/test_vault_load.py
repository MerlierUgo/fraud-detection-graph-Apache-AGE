"""Raw vault and business vault loaded from stg follow the Data Vault 2.0 rules."""

from __future__ import annotations

import hashlib

import pytest

from vault.loader import bk_expr, load_raw_vault
from vault.model import HUBS, SOURCES, Key, expected_tables, link_defs, sat_parent_column

pytestmark = pytest.mark.db


def one(conn, sql, *args):
    return conn.execute(sql, args or None).fetchone()[0]


def test_job_recorded_in_ops(conn):
    status, code = conn.execute(
        "SELECT status, return_code FROM ops.job_runs WHERE job_name = 'vault_load' "
        "ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    assert (status, code) in {("ok", 0), ("warning", 2)}


def test_every_table_loaded(conn):
    for table in expected_tables():
        assert one(conn, f"SELECT count(*) FROM raw_vault.{table}") > 0, table


def test_hub_policy_has_every_policy_number_once(conn):
    expected = one(
        conn,
        """SELECT count(DISTINCT upper(trim(p))) FROM (
             SELECT policy_number p FROM stg.pa_policy UNION ALL
             SELECT policy_number FROM stg.cl_claim UNION ALL
             SELECT policy_number FROM stg.crm_application WHERE policy_number IS NOT NULL) x""",
    )
    assert one(conn, "SELECT count(*) FROM raw_vault.hub_policy") == expected


def test_party_mentions_are_kept_apart_per_system(conn):
    rows = dict(
        conn.execute("SELECT key_domain, count(*) FROM raw_vault.hub_party GROUP BY 1").fetchall()
    )
    assert rows["PA"] == one(conn, "SELECT count(DISTINCT party_id) FROM stg.pa_party")
    assert rows["CL"] == one(conn, "SELECT count(DISTINCT claim_party_id) FROM stg.cl_claim_party")
    assert rows["RSR"] == one(conn, "SELECT count(*) FROM ext.rsr_registration")


def test_hash_key_is_md5_of_normalised_business_key(conn):
    """The hash can be recomputed anywhere (Python, Snowflake...) from the business key."""
    party_id, hk = conn.execute(
        "SELECT party_key, party_hk FROM raw_vault.hub_party WHERE key_domain = 'PA' LIMIT 1"
    ).fetchone()
    assert hk == hashlib.md5(f"PA||{party_id.strip().upper()}".encode()).hexdigest()
    policy, hk = conn.execute(
        "SELECT policy_number, policy_hk FROM raw_vault.hub_policy LIMIT 1"
    ).fetchone()
    assert hk == hashlib.md5(policy.encode()).hexdigest()


@pytest.mark.parametrize("raw", ["0123.456.749", "BE0123456749", "BE 0123 456 749", "123456749"])
def test_bce_formats_collapse_to_one_key(conn, raw):
    expr = bk_expr(HUBS["company"], Key("company", "%s"))
    assert one(conn, f"SELECT {expr}", raw) == "0123456749"


def test_bce_normalisation_matches_graydon(conn):
    """Every company number typed in the internal systems resolves to a Graydon company."""
    orphans = one(
        conn,
        """SELECT count(*) FROM raw_vault.hub_company h
           WHERE NOT EXISTS (SELECT 1 FROM raw_vault.sat_company_graydon s
                             WHERE s.company_hk = h.company_hk)""",
    )
    assert orphans == 0


def test_links_and_satellites_point_to_existing_keys(conn):
    for name, ld in link_defs().items():
        for col, hub in ld.hub_columns:
            n = one(
                conn,
                f"""SELECT count(*) FROM raw_vault.link_{name} l WHERE NOT EXISTS (
                    SELECT 1 FROM raw_vault.hub_{hub} h WHERE h.{hub}_hk = l.{col}_hk)""",
            )
            assert n == 0, f"link_{name}.{col}_hk"
    for src in SOURCES:
        for sat in src.sats:
            parent = sat_parent_column(src, sat)
            kind, pname = src.parent_of(sat)
            target = f"hub_{src.keys[pname].hub}" if kind == "hub" else f"link_{pname}"
            n = one(
                conn,
                f"""SELECT count(*) FROM raw_vault.{sat.table} s WHERE NOT EXISTS (
                    SELECT 1 FROM raw_vault.{target} t WHERE t.{parent} = s.{parent})""",
            )
            assert n == 0, sat.table


def test_no_two_consecutive_identical_versions(conn):
    for src in SOURCES:
        for sat in src.sats:
            parent = sat_parent_column(src, sat)
            n = one(
                conn,
                f"""SELECT count(*) FROM (
                      SELECT hash_diff, lag(hash_diff) OVER (PARTITION BY {parent}
                                                             ORDER BY load_dts) AS prev
                      FROM raw_vault.{sat.table}) x WHERE hash_diff = prev""",
            )
            assert n == 0, sat.table


def test_satellite_keeps_exactly_the_changes(conn):
    """Independent recount on stg: a policy version is kept iff its content changed."""
    sat = next(s for src in SOURCES for s in src.sats if s.name == "policy_pa")
    cols = ", ".join(sat.columns)
    changed = one(
        conn,
        f"""SELECT count(*) FROM (
              SELECT row({cols}) AS r, lag(row({cols})) OVER (PARTITION BY policy_number
                                                            ORDER BY extract_date) AS prev
              FROM stg.pa_policy) x WHERE prev IS NULL OR r IS DISTINCT FROM prev""",
    )
    assert one(conn, "SELECT count(*) FROM raw_vault.sat_policy_pa") == changed
    # premium indexation every January: policies live several years have several versions
    assert one(conn, "SELECT max(n) FROM (SELECT count(*) n FROM raw_vault.sat_policy_pa "
                     "GROUP BY policy_hk) x") >= 3  # fmt: skip


def test_history_is_replayable(conn):
    """A claim that was open then closed has both versions, in order."""
    statuses = conn.execute(
        """SELECT array_agg(status ORDER BY load_dts) FROM raw_vault.sat_claim_cl
           GROUP BY claim_hk HAVING count(*) > 1 LIMIT 50"""
    ).fetchall()
    assert statuses and all(s[0][0] == "open" for s in statuses)


def test_second_load_inserts_nothing(conn):
    result = load_raw_vault(conn, skip_loaded=False)
    assert result.batches > 30
    assert sum(result.inserted.values()) == 0, {k: v for k, v in result.inserted.items() if v}


def test_current_views_have_one_row_per_key(conn):
    for src in SOURCES:
        for sat in src.sats:
            parent = sat_parent_column(src, sat)
            n, d = conn.execute(
                f"SELECT count(*), count(DISTINCT {parent}) FROM biz_vault.{sat.table}_current"
            ).fetchone()
            assert (
                n == d == one(conn, f"SELECT count(DISTINCT {parent}) FROM raw_vault.{sat.table}")
            )


def test_pit_matches_latest_version_at_snapshot(conn):
    mismatches = one(
        conn,
        """SELECT count(*) FROM biz_vault.pit_policy p
           WHERE p.sat_policy_pa_ldts IS DISTINCT FROM (
               SELECT max(s.load_dts) FROM raw_vault.sat_policy_pa s
               WHERE s.policy_hk = p.policy_hk AND s.load_dts <= p.snapshot_date)""",
    )
    assert mismatches == 0
    assert (
        one(conn, "SELECT count(*) FROM biz_vault.pit_claim WHERE sat_claim_cl_ldts IS NULL") == 0
    )


def test_bridge_has_one_row_per_claim_with_its_policy(conn):
    n, with_policy, with_holder = conn.execute(
        "SELECT count(*), count(policy_hk), count(holder_party_hk) FROM biz_vault.bridge_claim"
    ).fetchone()
    assert n == with_policy == with_holder == one(conn, "SELECT count(*) FROM raw_vault.hub_claim")


def test_vehicle_std_reconciles_plate_formats(conn):
    """The same plate typed differently in PA and CL standardises to one value."""
    n = one(
        conn,
        """SELECT count(*) FROM biz_vault.csat_vehicle_std a
           JOIN biz_vault.csat_vehicle_std b ON a.plate_std = b.plate_std
           WHERE a.record_source = 'POLICY_ADMIN' AND b.record_source = 'CLAIMS_SYS'""",
    )
    assert n > 0


def test_refuses_to_mix_two_worlds(conn):
    """If stg now holds another dataset than the vault, a normal run stops (exit 1)."""
    from vault.__main__ import main

    conn.execute("UPDATE ops.vault_source SET dataset_sha256 = 'another-world'")
    try:
        assert main([]) == 1
    finally:
        assert main(["--rebuild"]) in (0, 2)
