-- =============================================================================
-- Raw vault: SATELLITES (descriptive attributes, full history)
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

--
-- One satellite per source table (split by source: each system has its own data quality
-- and rhythm). A new row only when hash_diff differs from the LATEST row of the key.
--   hash_diff  MD5 of all descriptive columns, trimmed, NULL as '', '||' between them
--   PRIMARY KEY (parent hash key, load_dts): at most one version per key and batch


-- POLICY_ADMIN description of a party: identity, contact, address.
-- Source: stg.pa_party
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_pa (
    party_hk        char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    party_type      character(1),
    first_name      text,
    last_name       text,
    birth_date      date,
    gender          character(1),
    company_name    text,
    bce             text,
    phone           text,
    email           text,
    street          text,
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    language        character(2),
    PRIMARY KEY (party_hk, load_dts)
);

-- Policy terms and lifecycle: status, end, premium (new version every January
-- through indexation), risk address for home policies.
-- Source: stg.pa_policy
CREATE TABLE IF NOT EXISTS raw_vault.sat_policy_pa (
    policy_hk            char(32)   NOT NULL,
    load_dts             timestamp  NOT NULL,
    record_source        text       NOT NULL,
    hash_diff            char(32)   NOT NULL,
    product              text,
    start_date           date,
    end_date             date,
    status               text,
    termination_reason   text,
    annual_premium       numeric(10,2),
    risk_street          text,
    risk_house_number    text,
    risk_box             text,
    risk_postcode        text,
    risk_city            text,
    PRIMARY KEY (policy_hk, load_dts)
);

-- Vehicle as known by POLICY_ADMIN.
-- Source: stg.pa_vehicle
CREATE TABLE IF NOT EXISTS raw_vault.sat_vehicle_pa (
    vehicle_hk      char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    plate           text,
    vin             text,
    make            text,
    model           text,
    model_year      integer,
    PRIMARY KEY (vehicle_hk, load_dts)
);

-- Broker details.
-- Source: stg.pa_broker
CREATE TABLE IF NOT EXISTS raw_vault.sat_broker_pa (
    broker_hk       char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    broker_name     text,
    bce             text,
    fsma_number     text,
    street          text,
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    PRIMARY KEY (broker_hk, load_dts)
);

-- Claim lifecycle: one version per status / payment change. Garage and expert
-- are free text: no reliable key, so they are attributes here, not hubs.
-- Source: stg.cl_claim
CREATE TABLE IF NOT EXISTS raw_vault.sat_claim_cl (
    claim_hk              char(32)   NOT NULL,
    load_dts              timestamp  NOT NULL,
    record_source         text       NOT NULL,
    hash_diff             char(32)   NOT NULL,
    incident_type         text,
    occurrence_date       date,
    report_date           date,
    occurrence_postcode   text,
    occurrence_city       text,
    amount_claimed        numeric(12,2),
    amount_paid           numeric(12,2),
    severity              text,
    status                text,
    closing_date          date,
    garage_name           text,
    garage_bce            text,
    expert_name           text,
    PRIMARY KEY (claim_hk, load_dts)
);

-- Party of a claim as typed by the handler (noisiest source).
-- Source: stg.cl_claim_party
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_cl (
    party_hk        char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    first_name      text,
    last_name       text,
    birth_date      date,
    phone           text,
    street          text,
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    plate           text,
    PRIMARY KEY (party_hk, load_dts)
);

-- Vehicle of a claim (VIN often missing for third parties).
-- Source: stg.cl_claim_vehicle
CREATE TABLE IF NOT EXISTS raw_vault.sat_vehicle_cl (
    vehicle_hk      char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    plate           text,
    vin             text,
    make            text,
    model           text,
    PRIMARY KEY (vehicle_hk, load_dts)
);

-- Application lifecycle (submitted -> accepted / refused).
-- Source: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.sat_application_crm (
    application_hk       char(32)   NOT NULL,
    load_dts             timestamp  NOT NULL,
    record_source        text       NOT NULL,
    hash_diff            char(32)   NOT NULL,
    application_date     date,
    product              text,
    declared_claims_5y   integer,
    status               text,
    decision_date        date,
    decision_reason      text,
    PRIMARY KEY (application_hk, load_dts)
);

-- Applicant identity as typed online.
-- Source: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_crm (
    party_hk        char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    first_name      text,
    last_name       text,
    birth_date      date,
    phone           text,
    email           text,
    street          text,
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    PRIMARY KEY (party_hk, load_dts)
);

-- Vehicle declared on an application.
-- Source: stg.crm_application
CREATE TABLE IF NOT EXISTS raw_vault.sat_vehicle_crm (
    vehicle_hk      char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    plate           text,
    vin             text,
    PRIMARY KEY (vehicle_hk, load_dts)
);

-- Graydon company profile, incl. financial distress signals.
-- Source: ext.graydon_company
CREATE TABLE IF NOT EXISTS raw_vault.sat_company_graydon (
    company_hk      char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    company_name    text,
    legal_form      text,
    nace_code       text,
    nace_label      text,
    founding_date   date,
    employees       integer,
    equity_eur      bigint,
    payment_score   integer,
    status          text,
    street          text,
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    PRIMARY KEY (company_hk, load_dts)
);

-- Director identity (Graydon).
-- Source: ext.graydon_director
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_graydon_dir (
    party_hk        char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    first_name      text,
    last_name       text,
    birth_date      date,
    PRIMARY KEY (party_hk, load_dts)
);

-- Directorship attributes (link satellite).
-- Source: ext.graydon_director
CREATE TABLE IF NOT EXISTS raw_vault.sat_company_director_graydon (
    company_director_hk   char(32)   NOT NULL,
    load_dts              timestamp  NOT NULL,
    record_source         text       NOT NULL,
    hash_diff             char(32)   NOT NULL,
    role                  text,
    start_date            date,
    PRIMARY KEY (company_director_hk, load_dts)
);

-- Person shareholder identity (Graydon).
-- Source: ext.graydon_shareholder
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_graydon_sh (
    party_hk            char(32)   NOT NULL,
    load_dts            timestamp  NOT NULL,
    record_source       text       NOT NULL,
    hash_diff           char(32)   NOT NULL,
    holder_name         text,
    holder_birth_date   date,
    PRIMARY KEY (party_hk, load_dts)
);

-- Shareholding percentage (link satellite).
-- Source: ext.graydon_shareholder
CREATE TABLE IF NOT EXISTS raw_vault.sat_company_owner_company_graydon (
    company_owner_company_hk   char(32)   NOT NULL,
    load_dts                   timestamp  NOT NULL,
    record_source              text       NOT NULL,
    hash_diff                  char(32)   NOT NULL,
    pct                        numeric(5,2),
    PRIMARY KEY (company_owner_company_hk, load_dts)
);

-- Shareholding percentage (link satellite).
-- Source: ext.graydon_shareholder
CREATE TABLE IF NOT EXISTS raw_vault.sat_company_owner_person_graydon (
    company_owner_person_hk   char(32)   NOT NULL,
    load_dts                  timestamp  NOT NULL,
    record_source             text       NOT NULL,
    hash_diff                 char(32)   NOT NULL,
    pct                       numeric(5,2),
    PRIMARY KEY (company_owner_person_hk, load_dts)
);

-- RSR (Datassur special risks register) entry.
-- Source: ext.rsr_registration
CREATE TABLE IF NOT EXISTS raw_vault.sat_party_rsr (
    party_hk            char(32)   NOT NULL,
    load_dts            timestamp  NOT NULL,
    record_source       text       NOT NULL,
    hash_diff           char(32)   NOT NULL,
    last_name           text,
    first_name          text,
    birth_date          date,
    postcode            text,
    registration_date   date,
    reason_code         text,
    reporting_insurer   text,
    PRIMARY KEY (party_hk, load_dts)
);

-- FRISS score of the claim, from the daily file (load_dts = file date).
-- Source: ext.friss_daily
CREATE TABLE IF NOT EXISTS raw_vault.sat_claim_friss (
    claim_hk        char(32)   NOT NULL,
    load_dts        timestamp  NOT NULL,
    record_source   text       NOT NULL,
    hash_diff       char(32)   NOT NULL,
    friss_score     integer,
    friss_alerts    text,
    PRIMARY KEY (claim_hk, load_dts)
);
