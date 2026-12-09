-- =============================================================================
-- Raw vault: LINKS (one row per relationship between business keys)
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


-- PA party (company holder) -> company, through the BCE it carries.
-- Fed by: stg.pa_party
CREATE TABLE IF NOT EXISTS raw_vault.link_party_company (
    party_company_hk           char(32)   PRIMARY KEY,
    party_hk                   char(32)   NOT NULL,
    company_hk                 char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_party_company_party ON raw_vault.link_party_company (party_hk);
CREATE INDEX IF NOT EXISTS link_party_company_company ON raw_vault.link_party_company (company_hk);

-- Policy -> holder party (PA).
-- Fed by: stg.pa_policy
CREATE TABLE IF NOT EXISTS raw_vault.link_policy_holder (
    policy_holder_hk           char(32)   PRIMARY KEY,
    policy_hk                  char(32)   NOT NULL,
    party_hk                   char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_policy_holder_policy ON raw_vault.link_policy_holder (policy_hk);
CREATE INDEX IF NOT EXISTS link_policy_holder_party ON raw_vault.link_policy_holder (party_hk);

-- Auto policy -> insured vehicle (PA). Home policies have no row here.
-- Fed by: stg.pa_policy
CREATE TABLE IF NOT EXISTS raw_vault.link_policy_vehicle (
    policy_vehicle_hk          char(32)   PRIMARY KEY,
    policy_hk                  char(32)   NOT NULL,
    vehicle_hk                 char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_policy_vehicle_policy ON raw_vault.link_policy_vehicle (policy_hk);
CREATE INDEX IF NOT EXISTS link_policy_vehicle_vehicle ON raw_vault.link_policy_vehicle (vehicle_hk);

-- Policy -> broker. Direct-channel policies (no broker) have no row here.
-- Fed by: stg.pa_policy
CREATE TABLE IF NOT EXISTS raw_vault.link_policy_broker (
    policy_broker_hk           char(32)   PRIMARY KEY,
    policy_hk                  char(32)   NOT NULL,
    broker_hk                  char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_policy_broker_policy ON raw_vault.link_policy_broker (policy_hk);
CREATE INDEX IF NOT EXISTS link_policy_broker_broker ON raw_vault.link_policy_broker (broker_hk);

-- Broker -> its company (BCE).
-- Fed by: stg.pa_broker
CREATE TABLE IF NOT EXISTS raw_vault.link_broker_company (
    broker_company_hk          char(32)   PRIMARY KEY,
    broker_hk                  char(32)   NOT NULL,
    company_hk                 char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_broker_company_broker ON raw_vault.link_broker_company (broker_hk);
CREATE INDEX IF NOT EXISTS link_broker_company_company ON raw_vault.link_broker_company (company_hk);

-- Claim -> policy it is declared on.
-- Fed by: stg.cl_claim
CREATE TABLE IF NOT EXISTS raw_vault.link_claim_policy (
    claim_policy_hk            char(32)   PRIMARY KEY,
    claim_hk                   char(32)   NOT NULL,
    policy_hk                  char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_claim_policy_claim ON raw_vault.link_claim_policy (claim_hk);
CREATE INDEX IF NOT EXISTS link_claim_policy_policy ON raw_vault.link_claim_policy (policy_hk);

-- Claim -> repairing garage, ONLY when the handler typed its BCE.
-- Garage names without BCE stay as text in sat_claim_cl (no business key).
-- Fed by: stg.cl_claim
CREATE TABLE IF NOT EXISTS raw_vault.link_claim_garage (
    claim_garage_hk            char(32)   PRIMARY KEY,
    claim_hk                   char(32)   NOT NULL,
    company_hk                 char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_claim_garage_claim ON raw_vault.link_claim_garage (claim_hk);
CREATE INDEX IF NOT EXISTS link_claim_garage_company ON raw_vault.link_claim_garage (company_hk);

-- Claim -> party involved. Dependent child key: role (insured, driver,
-- third_party, witness, passenger), part of the link hash.
-- Fed by: stg.cl_claim_party
CREATE TABLE IF NOT EXISTS raw_vault.link_claim_party (
    claim_party_hk             char(32)   PRIMARY KEY,
    claim_hk                   char(32)   NOT NULL,
    party_hk                   char(32)   NOT NULL,
    role                       text       NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_claim_party_claim ON raw_vault.link_claim_party (claim_hk);
CREATE INDEX IF NOT EXISTS link_claim_party_party ON raw_vault.link_claim_party (party_hk);

-- Claim -> vehicle involved. Dependent child key: role.
-- Fed by: stg.cl_claim_vehicle
CREATE TABLE IF NOT EXISTS raw_vault.link_claim_vehicle (
    claim_vehicle_hk           char(32)   PRIMARY KEY,
    claim_hk                   char(32)   NOT NULL,
    vehicle_hk                 char(32)   NOT NULL,
    role                       text       NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_claim_vehicle_claim ON raw_vault.link_claim_vehicle (claim_hk);
CREATE INDEX IF NOT EXISTS link_claim_vehicle_vehicle ON raw_vault.link_claim_vehicle (vehicle_hk);

-- Application -> applicant (CRM mention of a person).
-- Fed by: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.link_application_party (
    application_party_hk       char(32)   PRIMARY KEY,
    application_hk             char(32)   NOT NULL,
    party_hk                   char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_application_party_application ON raw_vault.link_application_party (application_hk);
CREATE INDEX IF NOT EXISTS link_application_party_party ON raw_vault.link_application_party (party_hk);

-- Application -> declared vehicle (only when plate or VIN given).
-- Fed by: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.link_application_vehicle (
    application_vehicle_hk     char(32)   PRIMARY KEY,
    application_hk             char(32)   NOT NULL,
    vehicle_hk                 char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_application_vehicle_application ON raw_vault.link_application_vehicle (application_hk);
CREATE INDEX IF NOT EXISTS link_application_vehicle_vehicle ON raw_vault.link_application_vehicle (vehicle_hk);

-- Application -> broker (broker channel only).
-- Fed by: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.link_application_broker (
    application_broker_hk      char(32)   PRIMARY KEY,
    application_hk             char(32)   NOT NULL,
    broker_hk                  char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_application_broker_application ON raw_vault.link_application_broker (application_hk);
CREATE INDEX IF NOT EXISTS link_application_broker_broker ON raw_vault.link_application_broker (broker_hk);

-- Application -> policy it produced (accepted applications only).
-- Fed by: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.link_application_policy (
    application_policy_hk      char(32)   PRIMARY KEY,
    application_hk             char(32)   NOT NULL,
    policy_hk                  char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_application_policy_application ON raw_vault.link_application_policy (application_hk);
CREATE INDEX IF NOT EXISTS link_application_policy_policy ON raw_vault.link_application_policy (policy_hk);

-- Company -> director (Graydon).
-- Fed by: ext.graydon_director
CREATE TABLE IF NOT EXISTS raw_vault.link_company_director (
    company_director_hk        char(32)   PRIMARY KEY,
    company_hk                 char(32)   NOT NULL,
    party_hk                   char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_company_director_company ON raw_vault.link_company_director (company_hk);
CREATE INDEX IF NOT EXISTS link_company_director_party ON raw_vault.link_company_director (party_hk);

-- Company -> company shareholder (Graydon). owner_company_hk
-- references hub_company too: the same hub plays two roles.
-- Fed by: ext.graydon_shareholder
CREATE TABLE IF NOT EXISTS raw_vault.link_company_owner_company (
    company_owner_company_hk   char(32)   PRIMARY KEY,
    company_hk                 char(32)   NOT NULL,
    owner_company_hk           char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_company_owner_company_company ON raw_vault.link_company_owner_company (company_hk);
CREATE INDEX IF NOT EXISTS link_company_owner_company_owner_company ON raw_vault.link_company_owner_company (owner_company_hk);

-- Company -> person shareholder (Graydon).
-- Fed by: ext.graydon_shareholder
CREATE TABLE IF NOT EXISTS raw_vault.link_company_owner_person (
    company_owner_person_hk    char(32)   PRIMARY KEY,
    company_hk                 char(32)   NOT NULL,
    party_hk                   char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL
);
CREATE INDEX IF NOT EXISTS link_company_owner_person_company ON raw_vault.link_company_owner_person (company_hk);
CREATE INDEX IF NOT EXISTS link_company_owner_person_party ON raw_vault.link_company_owner_person (party_hk);
