-- =============================================================================
-- Ground truth (schema truth). NEVER read by pipelines, ER, scenarios or scoring:
-- the pipeline role has no privilege on this schema (enforced by the database).
-- Readers, as admin: the back-test (phase 5), the ER evaluation (phase 3) and
-- scripts/check_generated_data.py.
-- =============================================================================

-- True positives and legit traps share one structure (v2 spec, section 4).
-- scenario_code: SC01..SC19b (data_gen/scenario_codes.py). entity_ids holds GOLDEN ids
-- ({"person": [...], "company": [...]}); backtest/mapping.py turns them into graph keys.
-- claim_ids holds claim numbers (the Claim key of the graph).
DROP TABLE IF EXISTS truth.benign_patterns;  -- v1 name of truth.legit_traps

DROP TABLE IF EXISTS truth.injected_patterns;
CREATE TABLE truth.injected_patterns (
    scenario_code  text   NOT NULL,
    pattern_id     text   NOT NULL PRIMARY KEY,
    pattern_type   text   NOT NULL,  -- ADDR_SHARED, ROLE_SWAP, ... (see docs/data_generation.md)
    family         text   NOT NULL,  -- repeated_entities, timing_roles, network_position, ...
    description    text,
    entity_ids     jsonb  NOT NULL,
    claim_ids      jsonb  NOT NULL   -- claims produced by this instance
);
CREATE INDEX ON truth.injected_patterns (scenario_code);

-- Look-alikes a scenario must NOT flag (apartment building, leasing fleet, large broker...).
DROP TABLE IF EXISTS truth.legit_traps;
CREATE TABLE truth.legit_traps (
    scenario_code  text   NOT NULL,
    pattern_id     text   NOT NULL PRIMARY KEY,
    pattern_type   text   NOT NULL,  -- APARTMENT_BUILDING, LEASING_FLEET, LARGE_BROKER, ...
    family         text   NOT NULL,
    description    text,
    entity_ids     jsonb  NOT NULL,
    claim_ids      jsonb  NOT NULL
);
CREATE INDEX ON truth.legit_traps (scenario_code);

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
