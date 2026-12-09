-- =============================================================================
-- External mocks (schema ext). Invented but plausible formats. Loaded by `make seed`.
-- Their identifiers never match internal keys directly: linking them is ER work.
-- =============================================================================

-- ---------------------------------------------------------------- Graydon
-- Company data: one full snapshot (extract_date = last month-end of the horizon).
DROP TABLE IF EXISTS ext.graydon_company;
CREATE TABLE ext.graydon_company (
    extract_date   date     NOT NULL,
    record_source  text     NOT NULL,  -- GRAYDON
    bce            text     NOT NULL,  -- official format 0123.456.749
    company_name   text,
    legal_form     text,               -- SRL/BV, SA/NV, ...
    nace_code      text,
    nace_label     text,
    founding_date  date,
    employees      integer,
    equity_eur     bigint,             -- negative = distressed
    payment_score  integer,            -- 0 (bad) .. 100 (good)
    status         text,               -- active | in_difficulty | bankrupt
    street         text,
    house_number   text,
    box            text,
    postcode       text,
    city           text
);

DROP TABLE IF EXISTS ext.graydon_director;
CREATE TABLE ext.graydon_director (
    extract_date        date  NOT NULL,
    record_source       text  NOT NULL,
    director_record_id  text  NOT NULL,  -- vendor row id
    bce                 text  NOT NULL,  -- company directed
    first_name          text,
    last_name           text,
    birth_date          date,            -- not always published
    role                text,
    start_date          date
);

DROP TABLE IF EXISTS ext.graydon_shareholder;
CREATE TABLE ext.graydon_shareholder (
    extract_date           date          NOT NULL,
    record_source          text          NOT NULL,
    shareholder_record_id  text          NOT NULL,  -- vendor row id
    bce                    text          NOT NULL,  -- company owned
    holder_type            text          NOT NULL,  -- company | person
    holder_bce             text,                    -- when holder_type = company
    holder_name            text,
    holder_birth_date      date,
    pct                    numeric(5,2)  NOT NULL
);

-- ---------------------------------------------------------------- Street register (UrbIS)
-- Mock of the official bilingual street register of Brussels (UrbIS / BeSt-Address): every
-- street of the 19 Brussels municipalities with its French and Dutch name. Public reference
-- data, used by entity resolution to recognise "Rue de la Loi" = "Wetstraat".
DROP TABLE IF EXISTS ext.street_register;
CREATE TABLE ext.street_register (
    extract_date   date  NOT NULL,
    record_source  text  NOT NULL,  -- URBIS
    street_id      text  NOT NULL,
    postcode       text  NOT NULL,
    street_fr      text  NOT NULL,
    street_nl      text  NOT NULL
);

-- ---------------------------------------------------------------- RSR (Datassur)
-- Special risks register: persons reported by insurers. Uppercase, no accents.
DROP TABLE IF EXISTS ext.rsr_registration;
CREATE TABLE ext.rsr_registration (
    extract_date       date  NOT NULL,
    record_source      text  NOT NULL,  -- RSR_DATASSUR
    rsr_id             text  NOT NULL,
    last_name          text,
    first_name         text,
    birth_date         date,
    postcode           text,
    registration_date  date,
    reason_code        text,
    reporting_insurer  text
);

-- ---------------------------------------------------------------- FRISS
-- Existing scoring tool: one daily file (data/generated/<run>/inbound/friss/), mirrored here.
DROP TABLE IF EXISTS ext.friss_daily;
CREATE TABLE ext.friss_daily (
    file_date      date     NOT NULL,
    record_source  text     NOT NULL,  -- FRISS
    claim_number   text     NOT NULL,
    friss_score    integer  NOT NULL,  -- 1..99, weak signal, NOT ground truth
    friss_alerts   text                -- ';'-separated: EARLY_CLAIM, HIGH_AMOUNT, LATE_REPORT
);
