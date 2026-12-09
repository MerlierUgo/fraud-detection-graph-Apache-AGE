"""Refresh of the derived business-vault tables (PIT, bridge). Views need no refresh."""

from __future__ import annotations

import psycopg


def _validity(sat: str, key: str) -> str:
    return (
        f"SELECT {key}, load_dts, lead(load_dts) OVER (PARTITION BY {key} ORDER BY load_dts)"
        f" AS valid_to FROM raw_vault.{sat}"
    )


def _valid_on(alias: str, key: str) -> str:
    return (
        f"{alias}.{key} = h.{key} AND {alias}.load_dts <= c.snapshot_date "
        f"AND ({alias}.valid_to IS NULL OR {alias}.valid_to > c.snapshot_date)"
    )


REFRESH: dict[str, str] = {
    "biz_vault.snapshot_calendar": """
        INSERT INTO biz_vault.snapshot_calendar (snapshot_date)
        SELECT (date_trunc('month', m) + interval '1 month - 1 day')::date
        FROM generate_series(
            (SELECT date_trunc('month', min(load_dts)) FROM raw_vault.sat_policy_pa),
            (SELECT max(load_dts) FROM raw_vault.sat_policy_pa),
            interval '1 month') AS m""",
    # PIT = for each key and month end, the satellite version valid on that date. Each
    # version is valid from its load_dts to the next one (lead): a range join against a
    # 36-row calendar, instead of one 'latest version <= date' subquery per cell.
    "biz_vault.pit_policy": f"""
        WITH sp AS ({_validity("sat_policy_pa", "policy_hk")})
        INSERT INTO biz_vault.pit_policy (policy_hk, snapshot_date, sat_policy_pa_ldts)
        SELECT h.policy_hk, c.snapshot_date, sp.load_dts
        FROM raw_vault.hub_policy h
        JOIN biz_vault.snapshot_calendar c ON c.snapshot_date >= h.load_dts::date
        LEFT JOIN sp ON {_valid_on("sp", "policy_hk")}""",
    "biz_vault.pit_claim": f"""
        WITH sc AS ({_validity("sat_claim_cl", "claim_hk")}),
             sf AS ({_validity("sat_claim_friss", "claim_hk")})
        INSERT INTO biz_vault.pit_claim
            (claim_hk, snapshot_date, sat_claim_cl_ldts, sat_claim_friss_ldts)
        SELECT h.claim_hk, c.snapshot_date, sc.load_dts, sf.load_dts
        FROM raw_vault.hub_claim h
        JOIN biz_vault.snapshot_calendar c ON c.snapshot_date >= h.load_dts::date
        LEFT JOIN sc ON {_valid_on("sc", "claim_hk")}
        LEFT JOIN sf ON {_valid_on("sf", "claim_hk")}""",
    "biz_vault.bridge_claim": """
        INSERT INTO biz_vault.bridge_claim
            (claim_hk, claim_number, policy_hk, policy_number, holder_party_hk, broker_hk,
             vehicle_hk)
        SELECT c.claim_hk, c.claim_number, p.policy_hk, p.policy_number, ph.party_hk,
               pb.broker_hk, pv.vehicle_hk
        FROM raw_vault.hub_claim c
        LEFT JOIN raw_vault.link_claim_policy cp ON cp.claim_hk = c.claim_hk
        LEFT JOIN raw_vault.hub_policy p ON p.policy_hk = cp.policy_hk
        LEFT JOIN raw_vault.link_policy_holder ph ON ph.policy_hk = p.policy_hk
        LEFT JOIN raw_vault.link_policy_broker pb ON pb.policy_hk = p.policy_hk
        LEFT JOIN raw_vault.link_policy_vehicle pv ON pv.policy_hk = p.policy_hk""",
}


def refresh_business_vault(conn: psycopg.Connection) -> dict[str, int]:
    """Rebuild PIT and bridge tables in one transaction (readers never see them empty)."""
    counts = {}
    try:
        for table, sql in REFRESH.items():
            conn.execute(f"TRUNCATE {table}")
            counts[table] = conn.execute(sql).rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return counts
