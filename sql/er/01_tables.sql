-- =============================================================================
-- Entity resolution (schema er): tables. DERIVED from the vault, rebuilt by every ER run
-- (DROP + CREATE + INSERT in one transaction): ER is a business rule, so it is recomputed from
-- scratch whenever data or rules change. See docs/entity_resolution.md.
--
-- Vocabulary:
--   mention  one record of a thing in one system (a raw-vault hub key, or an address
--            written in one satellite version)
--   entity   the real-world thing several mentions describe (resolved person, address...)
--   xref     mention -> entity: the "same-as" link of Data Vault terminology
-- Entity ids are deterministic (hash of the smallest member key): rerunning on the same data
-- gives the same ids, but an id changes when its cluster merges with another one.
-- Derived tables are DROPPED and recreated by every run (same transaction as the rebuild):
-- a column added here is picked up immediately, no migration needed.
-- =============================================================================
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'er' LOOP
        EXECUTE format('DROP TABLE er.%I CASCADE', r.tablename);
    END LOOP;
END
$$;

-- ------------------------------------------------------------------- addresses
-- Brussels street names in both languages, from the street register (ext.street_register,
-- mock of UrbIS): 'RUE DE LA LOI' and 'WETSTRAAT' share one street_key.
CREATE TABLE er.street_alias (
    postcode    text  NOT NULL,
    street_std  text  NOT NULL,
    street_key  text  NOT NULL,
    PRIMARY KEY (postcode, street_std)
);

-- One row per address written in one satellite version (grain of the history).
CREATE TABLE er.address_mention (
    mention_id     char(32)   PRIMARY KEY,  -- md5(satellite || parent key || load_dts)
    source_sat     text       NOT NULL,     -- sat_party_pa, sat_policy_pa (risk address)...
    parent_hk      char(32)   NOT NULL,     -- party / policy / broker / company hash key
    load_dts       timestamp  NOT NULL,
    valid_to       timestamp,               -- next version of the same parent (NULL = current)
    record_source  text       NOT NULL,
    street         text,                    -- raw, as typed
    house_number   text,
    box            text,
    postcode       text,
    city           text,
    street_key     text,                    -- standardised, language-independent
    number_std     text,
    box_std        text,
    building_key   text,                    -- postcode | street_key | number
    unit_key       text,                    -- building_key | box ('' = house); NULL = unknown unit
    building_id    char(32),
    address_id     char(32)
);
CREATE INDEX address_mention_parent ON er.address_mention (parent_hk);
CREATE INDEX address_mention_address ON er.address_mention (address_id);

-- Building = street + number. An apartment building has several units (boxes).
CREATE TABLE er.building (
    building_id   char(32)  PRIMARY KEY,
    building_key  text      NOT NULL,
    postcode      text      NOT NULL,
    street_key    text      NOT NULL,
    house_number  text      NOT NULL,
    n_units       integer   NOT NULL,       -- distinct boxes seen (0 = single house)
    n_mentions    integer   NOT NULL
);

-- Address = one dwelling (unit). An address mention without its box in a building with
-- several units cannot be placed in a unit: it only gets a building_id.
CREATE TABLE er.address (
    address_id    char(32)  PRIMARY KEY,
    unit_key      text      NOT NULL,
    building_id   char(32)  NOT NULL,
    box           text,
    label         text,                     -- most frequent raw spelling, for display
    n_mentions    integer   NOT NULL
);

-- ------------------------------------------------------------------- persons
-- One row per person mention (hub_party key), standardised. Company parties excluded.
CREATE TABLE er.person_mention (
    party_hk       char(32)  PRIMARY KEY,
    key_domain     text      NOT NULL,      -- PA, CL, CRM, GRAYDON_DIR, GRAYDON_SH, RSR
    party_key      text      NOT NULL,
    record_source  text      NOT NULL,
    first_name     text,                    -- standardised (er.std_name)
    last_name      text,
    birth_date     date,
    gender         char(1),
    phone          text,                    -- E.164
    email          text,
    postcode       text,                    -- current
    address_ids    char(32)[] NOT NULL,     -- every address ever recorded for this mention
    building_ids   char(32)[] NOT NULL,
    roles          text[]     NOT NULL      -- claim roles (CL), empty elsewhere
);

-- Candidate pairs produced by blocking (party_hk_1 < party_hk_2).
CREATE TABLE er.person_candidate (
    party_hk_1  char(32)  NOT NULL,
    party_hk_2  char(32)  NOT NULL,
    blocks      text[]    NOT NULL,         -- which blocking keys proposed the pair
    PRIMARY KEY (party_hk_1, party_hk_2)
);

-- Decision of the matching rules on each candidate pair (er/person_rules.py).
CREATE TABLE er.person_match (
    party_hk_1  char(32)  NOT NULL,
    party_hk_2  char(32)  NOT NULL,
    score       real      NOT NULL,
    decision    text      NOT NULL,         -- match | review | non_match
    reasons     text[]    NOT NULL,
    PRIMARY KEY (party_hk_1, party_hk_2)
);

CREATE TABLE er.person (
    person_id    char(32)  PRIMARY KEY,
    first_name   text,
    last_name    text,
    birth_date   date,
    n_mentions   integer   NOT NULL,
    domains      text[]    NOT NULL         -- systems that know this person
);

CREATE TABLE er.person_xref (
    party_hk    char(32)  PRIMARY KEY,
    person_id   char(32)  NOT NULL,
    method      text      NOT NULL,         -- singleton | rules
    confidence  real      NOT NULL          -- best match score that attached it (1 = alone)
);
CREATE INDEX person_xref_person ON er.person_xref (person_id);

-- ------------------------------------------------------------------- vehicles
CREATE TABLE er.vehicle_mention (
    vehicle_hk     char(32)  PRIMARY KEY,
    key_domain     text      NOT NULL,
    record_source  text      NOT NULL,
    plate          text,                    -- standardised (biz_vault.csat_vehicle_std)
    vin            text,
    make           text,
    model          text,
    policy_hks     char(32)[] NOT NULL      -- policies this mention is attached to (context)
);

CREATE TABLE er.vehicle_candidate (
    vehicle_hk_1  char(32)  NOT NULL,
    vehicle_hk_2  char(32)  NOT NULL,
    blocks        text[]    NOT NULL,
    PRIMARY KEY (vehicle_hk_1, vehicle_hk_2)
);

CREATE TABLE er.vehicle_match (
    vehicle_hk_1  char(32)  NOT NULL,
    vehicle_hk_2  char(32)  NOT NULL,
    score         real      NOT NULL,
    decision      text      NOT NULL,
    reasons       text[]    NOT NULL,
    PRIMARY KEY (vehicle_hk_1, vehicle_hk_2)
);

CREATE TABLE er.vehicle (
    vehicle_id  char(32)  PRIMARY KEY,
    vin         text,
    plates      text[]    NOT NULL,         -- a car changes plate with its owner
    make        text,
    model       text,
    n_mentions  integer   NOT NULL
);

CREATE TABLE er.vehicle_xref (
    vehicle_hk  char(32)  PRIMARY KEY,
    vehicle_id  char(32)  NOT NULL,
    method      text      NOT NULL,
    confidence  real      NOT NULL
);
CREATE INDEX vehicle_xref_vehicle ON er.vehicle_xref (vehicle_id);

-- ------------------------------------------------------- companies, garages, experts
-- Companies are already resolved by their BCE in the raw vault (hub_company).
CREATE TABLE er.company (
    company_hk  char(32)  PRIMARY KEY,
    bce         text      NOT NULL,
    -- display form of the v2 spec (0xxx.xxx.xxx): the LegalParty key in the graph
    bce_number  text      GENERATED ALWAYS AS
                    (substr(bce, 1, 4) || '.' || substr(bce, 5, 3) || '.' || substr(bce, 8, 3)) STORED,
    name        text,
    name_std    text,
    building_id char(32)                    -- registered office
);

-- Repairing garage of each claim: by BCE when typed, else by name against Graydon.
CREATE TABLE er.claim_garage (
    claim_hk    char(32)  PRIMARY KEY,
    company_hk  char(32)  NOT NULL,
    method      text      NOT NULL          -- bce | name
);

-- Claim experts: free text only ("D. Navez", "NAVEZ Danièle", "Danièle Navez").
CREATE TABLE er.expert (
    expert_id   char(32)  PRIMARY KEY,
    name_key    text      NOT NULL,         -- LAST NAME | first initial
    label       text      NOT NULL,
    n_claims    integer   NOT NULL
);

CREATE TABLE er.claim_expert (
    claim_hk   char(32)  PRIMARY KEY,
    expert_id  char(32)  NOT NULL
);
