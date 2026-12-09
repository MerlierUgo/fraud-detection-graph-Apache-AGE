-- =============================================================================
-- Ground truth (schema truth). NEVER read by pipelines, ER, scenarios or scoring:
-- the pipeline role has no privilege on this schema (enforced by the database).
-- Readers: the back-test (phase 5) and the ER evaluation (phase 3), as admin.
-- =============================================================================

DROP TABLE IF EXISTS truth.injected_patterns;
CREATE TABLE truth.injected_patterns (
    pattern_id     text   NOT NULL PRIMARY KEY,
    pattern_type   text   NOT NULL,  -- ADDR_SHARED, ROLE_SWAP, ... (see docs/data_generation.md)
    family         text   NOT NULL,  -- repeated_entities, timing_roles, network_position, ...
    description    text,
    entity_ids     jsonb  NOT NULL,  -- {"person": [...], "address": [...]} golden ids
    claim_numbers  jsonb  NOT NULL   -- claims produced by this instance
);

DROP TABLE IF EXISTS truth.benign_patterns;
CREATE TABLE truth.benign_patterns (
    benign_id      text   NOT NULL PRIMARY KEY,
    benign_type    text   NOT NULL,  -- APARTMENT_BUILDING, LEASING_FLEET, LARGE_BROKER, ...
    family         text   NOT NULL,  -- family of the fraud scenario it looks like
    description    text,
    entity_ids     jsonb  NOT NULL,
    claim_numbers  jsonb  NOT NULL
);

DROP TABLE IF EXISTS truth.claim_label;
CREATE TABLE truth.claim_label (
    claim_number     text     NOT NULL PRIMARY KEY,
    golden_claim_id  text     NOT NULL,
    is_fraud         boolean  NOT NULL,
    pattern_ids      jsonb    NOT NULL
);

-- Source record -> golden entity. extract_date is set for addresses (they change per version).
DROP TABLE IF EXISTS truth.entity_map;
CREATE TABLE truth.entity_map (
    record_source  text  NOT NULL,
    source_table   text  NOT NULL,
    source_key     text  NOT NULL,
    extract_date   date,
    entity_type    text  NOT NULL,  -- person | address | vehicle | company | broker | expert | policy | claim
    golden_id      text  NOT NULL
);
CREATE INDEX ON truth.entity_map (source_table, source_key);
CREATE INDEX ON truth.entity_map (entity_type, golden_id);

-- Clean golden entities, for ER evaluation.
DROP TABLE IF EXISTS truth.golden_person;
CREATE TABLE truth.golden_person (
    person_id     text  NOT NULL PRIMARY KEY,
    first_name    text  NOT NULL,
    last_name     text  NOT NULL,
    birth_date    date  NOT NULL,
    gender        char(1),
    language      char(2),
    household_id  text
);

DROP TABLE IF EXISTS truth.golden_address;
CREATE TABLE truth.golden_address (
    address_id    text  NOT NULL PRIMARY KEY,
    street_fr     text,
    street_nl     text,
    house_number  text,
    box           text,
    postcode      text,
    locality_fr   text,
    locality_nl   text,
    building_id   text
);

DROP TABLE IF EXISTS truth.golden_vehicle;
CREATE TABLE truth.golden_vehicle (
    vehicle_id        text  NOT NULL PRIMARY KEY,
    vin               text  NOT NULL,
    make              text,
    model             text,
    model_year        integer,
    owner_company_id  text
);

DROP TABLE IF EXISTS truth.golden_company;
CREATE TABLE truth.golden_company (
    company_id  text  NOT NULL PRIMARY KEY,
    bce         text  NOT NULL,
    name        text,
    kind        text,
    status      text
);
