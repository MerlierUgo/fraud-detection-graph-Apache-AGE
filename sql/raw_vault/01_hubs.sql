-- =============================================================================
-- Raw vault: HUBS (one row per business key, forever)
-- Generated once from vault/model.py, then maintained by hand.
-- tests/vault/test_model.py checks it stays in line with the metadata.
--
-- Persistent, insert-only layer: CREATE IF NOT EXISTS, never dropped by a normal run
-- (only `make pipeline ARGS=--rebuild`). No foreign keys: as on Snowflake, integrity
-- (every link / satellite key exists in its hub) is checked by tests, not enforced, so
-- hubs, links and satellites of a batch could be loaded in parallel.
--
-- Common columns:
--   <x>_hk         MD5 (hex) of the normalised business key; '||' between key parts
--   load_dts       when the record arrived = extract date of the source batch (simulated:
--                  the 36 monthly extracts are replayed in order, see docs/data_vault.md)
--   record_source  system that delivered it (POLICY_ADMIN, CLAIMS_SYS, ...)
-- =============================================================================


-- Insurance policies. Key: policy_number (AU-... / HO-...), shared by
-- POLICY_ADMIN, CLAIMS_SYS and CRM_APPS: a true cross-system business key.
CREATE TABLE IF NOT EXISTS raw_vault.hub_policy (
    policy_hk       char(32)   PRIMARY KEY,
    policy_number   text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Claims. Key: claim_number (CL-YYYY-nnnnnn), shared by CLAIMS_SYS and FRISS.
CREATE TABLE IF NOT EXISTS raw_vault.hub_claim (
    claim_hk        char(32)   PRIMARY KEY,
    claim_number    text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Brokers. Key: broker_code, shared by POLICY_ADMIN and CRM_APPS.
CREATE TABLE IF NOT EXISTS raw_vault.hub_broker (
    broker_hk       char(32)   PRIMARY KEY,
    broker_code     text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Subscription requests. Key: application_id (CRM_APPS only).
CREATE TABLE IF NOT EXISTS raw_vault.hub_application (
    application_hk  char(32)   PRIMARY KEY,
    application_id  text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Companies. Key: BCE / KBO number, the official Belgian company identifier,
-- shared by POLICY_ADMIN (company holders, brokers), CLAIMS_SYS (garages) and Graydon.
-- Normalised to its 10 digits (BE prefix, dots, spaces removed, leading 0 restored):
-- a pure format unification, the raw text stays in the satellites. Deliberate deviation
-- from 'trim + upper only', see docs/data_vault.md.
CREATE TABLE IF NOT EXISTS raw_vault.hub_company (
    company_hk      char(32)   PRIMARY KEY,
    bce             text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Persons / organisations AS RECORDED BY EACH SYSTEM ('mentions').
-- No system shares a person key (no national register number in the sources), so the
-- business key is (key_domain, local id): PA party_id, CL claim_party_id, CRM
-- application_id, GRAYDON_DIR / GRAYDON_SH record ids, RSR rsr_id. The key_domain keeps
-- 'PAP000123' of two systems apart (business key collision code).
-- Deciding that several mentions are the same human is entity resolution (phase 3),
-- a business rule: it never happens in the raw vault.
CREATE TABLE IF NOT EXISTS raw_vault.hub_party (
    party_hk        char(32)   PRIMARY KEY,
    key_domain      text       NOT NULL,
    party_key       text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);

-- Vehicles AS RECORDED BY EACH SYSTEM. The VIN would be the natural key, but it is
-- often missing (third parties) or mistyped, and the Belgian plate follows the owner,
-- not the car. Key: (key_domain, local id) like hub_party; VIN / plate live in the
-- satellites and are reconciled downstream.
CREATE TABLE IF NOT EXISTS raw_vault.hub_vehicle (
    vehicle_hk      char(32)   PRIMARY KEY,
    key_domain      text       NOT NULL,
    vehicle_key     text       NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL
);
