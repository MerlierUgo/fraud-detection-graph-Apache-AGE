-- =============================================================================
-- Staging (schema stg): monthly delta extracts of the 3 simulated source systems.
-- Loaded by `make seed` (role datagen); read-only for the pipeline role.
--
-- Every table carries:
--   extract_date   month-end extract in which the row arrived. A record appears when it is
--                  created or changed that month (several changes => last state only).
--                  Records older than the horizon arrive in the first (initial) extract.
--   record_source  source system: POLICY_ADMIN | CLAIMS_SYS | CRM_APPS
--
-- Data is deliberately dirty (typos, FR/NL addresses, plate / BCE formats, duplicates):
-- see docs/data_generation.md. Keys are local to each system: the same person has
-- different ids in different systems, sometimes several ids in the same system.
--
-- Re-run safe: tables are dropped and recreated on each `make seed`.
-- =============================================================================

-- ---------------------------------------------------------------- POLICY_ADMIN
-- Legacy policy administration: uppercase, no accents, careful input.
DROP TABLE IF EXISTS stg.pa_party;
CREATE TABLE stg.pa_party (
    extract_date   date        NOT NULL,
    record_source  text        NOT NULL,
    party_id       text        NOT NULL,  -- local key PAP..., one real person may have several
    party_type     char(1)     NOT NULL,  -- P person | C company
    first_name     text,
    last_name      text,
    birth_date     date,
    gender         char(1),
    company_name   text,                  -- company + legal form, for party_type C
    bce            text,                  -- company number, various formats
    phone          text,
    email          text,
    street         text,
    house_number   text,                  -- may contain the box: "12 bte 3", "12/3"
    box            text,
    postcode       text,
    city           text,
    language       char(2)                -- FR | NL
);

DROP TABLE IF EXISTS stg.pa_policy;
CREATE TABLE stg.pa_policy (
    extract_date        date          NOT NULL,
    record_source       text          NOT NULL,
    policy_number       text          NOT NULL,  -- business key AU-... / HO-...
    product             text          NOT NULL,  -- auto | home
    holder_party_id     text          NOT NULL,  -- -> stg.pa_party.party_id
    pa_vehicle_id       text,                    -- -> stg.pa_vehicle (auto)
    broker_code         text,                    -- -> stg.pa_broker; NULL = direct channel
    start_date          date          NOT NULL,
    end_date            date,
    status              text          NOT NULL,  -- active | terminated
    termination_reason  text,                    -- customer_request | non_payment | insurer_claims | insurer_fraud
    annual_premium      numeric(10,2) NOT NULL,  -- indexed every 1st of January (new version)
    risk_street         text,                    -- insured address (home)
    risk_house_number   text,
    risk_box            text,
    risk_postcode       text,
    risk_city           text
);

DROP TABLE IF EXISTS stg.pa_vehicle;
CREATE TABLE stg.pa_vehicle (
    extract_date   date     NOT NULL,
    record_source  text     NOT NULL,
    pa_vehicle_id  text     NOT NULL,  -- one record per (policy, vehicle)
    plate          text,               -- Belgian plate follows the owner, not the car!
    vin            text,               -- the stable vehicle identifier (may contain typos)
    make           text,
    model          text,
    model_year     integer
);

DROP TABLE IF EXISTS stg.pa_broker;
CREATE TABLE stg.pa_broker (
    extract_date   date  NOT NULL,
    record_source  text  NOT NULL,
    broker_code    text  NOT NULL,
    broker_name    text,
    bce            text,
    fsma_number    text,
    street         text,
    house_number   text,
    box            text,
    postcode       text,
    city           text
);

-- ---------------------------------------------------------------- CLAIMS_SYS
-- Claims handling: typed in a hurry from calls and accident reports, noisiest source.
DROP TABLE IF EXISTS stg.cl_claim;
CREATE TABLE stg.cl_claim (
    extract_date         date          NOT NULL,
    record_source        text          NOT NULL,
    claim_number         text          NOT NULL,  -- CL-YYYY-nnnnnn, sequential by report date
    policy_number        text          NOT NULL,
    incident_type        text          NOT NULL,  -- material_damage | bodily_injury | theft | glass_breakage | fire
    occurrence_date      date          NOT NULL,
    report_date          date          NOT NULL,
    occurrence_postcode  text,
    occurrence_city      text,
    amount_claimed       numeric(12,2) NOT NULL,
    amount_paid          numeric(12,2),           -- NULL while open
    severity             text,                    -- low | medium | high
    status               text          NOT NULL,  -- open | closed | refused (one version per change)
    closing_date         date,
    garage_name          text,                    -- free text, no garage key in this system
    garage_bce           text,                    -- often missing, various formats
    expert_name          text                     -- free text: "J. Dupont", "DUPONT Jean"...
);

DROP TABLE IF EXISTS stg.cl_claim_party;
CREATE TABLE stg.cl_claim_party (
    extract_date    date  NOT NULL,
    record_source   text  NOT NULL,
    claim_party_id  text  NOT NULL,  -- one row per (claim, person, role): no person key here
    claim_number    text  NOT NULL,
    role            text  NOT NULL,  -- insured | driver | third_party | witness | passenger
    first_name      text,
    last_name       text,
    birth_date      date,            -- often missing, especially for witnesses
    phone           text,
    street          text,            -- Brussels: FR or NL street name
    house_number    text,
    box             text,
    postcode        text,
    city            text,
    plate           text             -- vehicle of that party, if any
);

DROP TABLE IF EXISTS stg.cl_claim_vehicle;
CREATE TABLE stg.cl_claim_vehicle (
    extract_date      date  NOT NULL,
    record_source     text  NOT NULL,
    claim_vehicle_id  text  NOT NULL,
    claim_number      text  NOT NULL,
    role              text  NOT NULL,  -- insured | third_party
    plate             text,
    vin               text,            -- often missing for third parties
    make              text,
    model             text
);

-- ---------------------------------------------------------------- CRM_APPS
-- Subscription requests (online / broker). Two versions: submitted, then decided.
DROP TABLE IF EXISTS stg.crm_application;
CREATE TABLE stg.crm_application (
    extract_date        date     NOT NULL,
    record_source       text     NOT NULL,
    application_id      text     NOT NULL,
    application_date    date     NOT NULL,
    product             text     NOT NULL,
    first_name          text,
    last_name           text,
    birth_date          date,
    phone               text,
    email               text,
    street              text,
    house_number        text,
    box                 text,
    postcode            text,
    city                text,
    plate               text,
    vin                 text,
    broker_code         text,
    declared_claims_5y  integer,         -- claims declared by the applicant over 5 years
    status              text     NOT NULL,  -- submitted | accepted | refused
    decision_date       date,
    decision_reason     text,
    policy_number       text             -- set when accepted
);
