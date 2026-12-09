-- =============================================================================
-- Business vault: PIT and bridge tables. DERIVED and disposable: rebuilt from the raw vault
-- at the end of every load (TRUNCATE + INSERT in vault/business.py). Never a source of truth.
-- =============================================================================

-- Snapshot calendar: every month end covered by the data.
CREATE TABLE IF NOT EXISTS biz_vault.snapshot_calendar (
    snapshot_date  date  PRIMARY KEY
);

-- PIT (point-in-time): for each policy and month end, the load_dts of the satellite version
-- valid on that date. "What did we know about this policy on 2024-06-30?" becomes an equi-join
-- instead of a 'latest version <= date' subquery per satellite.
-- NULL when the satellite had no version yet (Snowflake implementations use a ghost record
-- instead, to keep inner joins: in PostgreSQL a LEFT JOIN is fine).
CREATE TABLE IF NOT EXISTS biz_vault.pit_policy (
    policy_hk           char(32)   NOT NULL,
    snapshot_date       date       NOT NULL,
    sat_policy_pa_ldts  timestamp,
    PRIMARY KEY (policy_hk, snapshot_date)
);

CREATE TABLE IF NOT EXISTS biz_vault.pit_claim (
    claim_hk              char(32)   NOT NULL,
    snapshot_date         date       NOT NULL,
    sat_claim_cl_ldts     timestamp,
    sat_claim_friss_ldts  timestamp,
    PRIMARY KEY (claim_hk, snapshot_date)
);

-- Bridge: the claim -> policy -> holder / broker / insured vehicle path pre-joined (one row
-- per claim). The most travelled path of the model, used by graph loading and the app.
-- Keys only (+ business keys for readability); attributes come from the satellites.
CREATE TABLE IF NOT EXISTS biz_vault.bridge_claim (
    claim_hk          char(32)  PRIMARY KEY,
    claim_number      text      NOT NULL,
    policy_hk         char(32),
    policy_number     text,
    holder_party_hk   char(32),
    broker_hk         char(32),
    vehicle_hk        char(32)  -- vehicle insured by the policy (PA mention)
);
