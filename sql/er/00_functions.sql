-- =============================================================================
-- Entity resolution (schema er): extensions and standardisation functions.
-- Run by the pipeline role at the start of every ER job (idempotent).
--
-- Extensions: fuzzystrmatch (soundex, dmetaphone, levenshtein), pg_trgm (trigram
-- similarity), unaccent. All three are "trusted" in PostgreSQL 16: a role with CREATE on
-- the database may install them, no superuser needed. They are installed in schema `er`
-- (not public) so they belong to this layer and resolve the same way on every machine.
-- Snowflake equivalents, for the real project: EDITDISTANCE, JAROWINKLER_SIMILARITY,
-- SOUNDEX, and COLLATE / TRANSLATE for accents.
--
-- Standardisation is a BUSINESS RULE (business vault side): it never alters the raw vault.
-- Every function is IMMUTABLE so it can be used in indexes and gives the same answer
-- whoever calls it.
-- =============================================================================
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch SCHEMA er;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA er;
CREATE EXTENSION IF NOT EXISTS unaccent SCHEMA er;

-- unaccent() is only STABLE (its dictionary could change) and, outside `public`, needs
-- the dictionary named explicitly. Wrapping it pins both.
CREATE OR REPLACE FUNCTION er.f_unaccent(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT er.unaccent('er.unaccent'::regdictionary, t) $$;

-- Person / company names: no accents, upper case, letters and spaces only.
-- "D'Hondt" -> "D HONDT", "Jean-Pierre" -> "JEAN PIERRE", "Chloé " -> "CHLOE"
CREATE OR REPLACE FUNCTION er.std_name(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT NULLIF(trim(regexp_replace(
        regexp_replace(upper(er.f_unaccent(t)), '[^A-Z ]', ' ', 'g'), '\s+', ' ', 'g')), '')
$$;

-- Belgian phone numbers to E.164: "0495 50 44 24", "0495/50.44.24", "0032495504424",
-- "+32 495 50 44 24" -> "+32495504424". Too short to be a number -> NULL.
CREATE OR REPLACE FUNCTION er.std_phone(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    WITH d AS (SELECT regexp_replace(coalesce(t, ''), '[^0-9+]', '', 'g') AS v)
    SELECT CASE
        WHEN length(regexp_replace(v, '\D', '', 'g')) < 8 THEN NULL
        WHEN v LIKE '+%'  THEN '+' || regexp_replace(v, '\D', '', 'g')
        WHEN v LIKE '00%' THEN '+' || substr(v, 3)
        WHEN v LIKE '0%'  THEN '+32' || substr(v, 2)
        ELSE '+32' || v
    END FROM d
$$;

CREATE OR REPLACE FUNCTION er.std_email(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT NULLIF(lower(trim(t)), '') $$;

-- Streets: expand the abbreviations seen in the sources, then no accents, upper case,
-- alphanumerics only. "R. du Marché" -> "RUE DU MARCHE", "ADOLPHE MAXSTR." ->
-- "ADOLPHE MAXSTRAAT", "Av. Louise" -> "AVENUE LOUISE".
-- FR/NL translation (Brussels) is NOT done here: see er.street_alias (street register).
CREATE OR REPLACE FUNCTION er.std_street(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    WITH u AS (SELECT upper(er.f_unaccent(trim(t))) AS v),
    e AS (
        SELECT regexp_replace(regexp_replace(regexp_replace(regexp_replace(
               regexp_replace(regexp_replace(regexp_replace(regexp_replace(v,
               '^R\.?\s+',   'RUE '),
               '^AV\.?\s+',  'AVENUE '),
               '^CH\.?\s+',  'CHAUSSEE '),
               '^BD\.?\s+',  'BOULEVARD '),
               '^PL\.?\s+',  'PLACE '),
               'STR\.?$',    'STRAAT'),
               'STWG\.?$',   'STEENWEG'),
               'LN\.?$',     'LAAN') AS v
        FROM u)
    SELECT NULLIF(trim(regexp_replace(regexp_replace(v, '[^A-Z0-9]', ' ', 'g'), '\s+', ' ', 'g')), '')
    FROM e
$$;

-- House number and box. The box may be typed inside the number: "12 bte 3", "12 boîte 3",
-- "12 bus 3", "12/3", "12 b3". A letter glued to the number is part of it: "41C".
-- Boxes lose their leading zeros ("01" = "1").
CREATE OR REPLACE FUNCTION er.house_number(hn text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT (regexp_match(upper(er.f_unaccent(coalesce(hn, ''))), '^\s*(\d+[A-Z]?)'))[1]
$$;

CREATE OR REPLACE FUNCTION er.house_box(hn text, box text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT NULLIF(ltrim(upper(coalesce(
        NULLIF(trim(box), ''),
        (regexp_match(upper(er.f_unaccent(coalesce(hn, ''))),
                      '^\s*\d+[A-Z]?\s*(?:BTE|BOITE|BUS|B|/)\s*([A-Z0-9]+)\s*$'))[1]
    )), '0'), '')
$$;

-- Company names without legal form: "Car Service Leduc SRL" = "CAR SERVICE LEDUC".
CREATE OR REPLACE FUNCTION er.std_company_name(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT NULLIF(trim(regexp_replace(
        ' ' || er.std_name(t) || ' ',
        ' (SRL|SPRL|SA|NV|BV|BVBA|SC|SCRL|CV|CVBA|ASBL|VZW|SNC|VOF) ', ' ', 'g')), '')
$$;
