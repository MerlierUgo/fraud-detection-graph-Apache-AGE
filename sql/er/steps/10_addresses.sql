-- =============================================================================
-- ER step 1: addresses (deterministic, before persons: person rules use address ids).
--
-- 1. every address written in the vault, one row per satellite version;
-- 2. standardised: street (abbreviations, accents), FR/NL alias for Brussels, number, box;
-- 3. building = postcode + street + number; unit (address) = building + box.
-- No fuzzy matching is needed here: the noise on addresses is format and language, not
-- typos (in real data, typos in street names would call for a similarity step too).
-- =============================================================================
TRUNCATE er.street_alias, er.address_mention, er.building, er.address;

-- Both spellings of every Brussels street point to the register id.
INSERT INTO er.street_alias (postcode, street_std, street_key)
SELECT DISTINCT ON (postcode, std) postcode, std, street_id
FROM (
    SELECT postcode, er.std_street(street_fr) AS std, street_id FROM ext.street_register
    UNION ALL
    SELECT postcode, er.std_street(street_nl), street_id FROM ext.street_register
) s
WHERE std IS NOT NULL
ORDER BY postcode, std, street_id;

WITH raw AS (
    SELECT 'sat_party_pa' AS sat, party_hk AS hk, load_dts, record_source,
           street, house_number, box, postcode, city
    FROM raw_vault.sat_party_pa
    UNION ALL
    SELECT 'sat_party_cl', party_hk, load_dts, record_source,
           street, house_number, box, postcode, city
    FROM raw_vault.sat_party_cl
    UNION ALL
    SELECT 'sat_party_crm', party_hk, load_dts, record_source,
           street, house_number, box, postcode, city
    FROM raw_vault.sat_party_crm
    UNION ALL
    SELECT 'sat_policy_pa', policy_hk, load_dts, record_source,
           risk_street, risk_house_number, risk_box, risk_postcode, risk_city
    FROM raw_vault.sat_policy_pa WHERE risk_street IS NOT NULL
    UNION ALL
    SELECT 'sat_broker_pa', broker_hk, load_dts, record_source,
           street, house_number, box, postcode, city
    FROM raw_vault.sat_broker_pa
    UNION ALL
    SELECT 'sat_company_graydon', company_hk, load_dts, record_source,
           street, house_number, box, postcode, city
    FROM raw_vault.sat_company_graydon
),
std AS (
    SELECT r.*,
           lead(r.load_dts) OVER (PARTITION BY r.sat, r.hk ORDER BY r.load_dts) AS valid_to,
           trim(r.postcode) AS pc,
           coalesce(a.street_key, 'S:' || er.std_street(r.street)) AS skey,
           er.house_number(r.house_number) AS num,
           er.house_box(r.house_number, r.box) AS bx
    FROM raw r
    LEFT JOIN er.street_alias a
           ON a.postcode = trim(r.postcode) AND a.street_std = er.std_street(r.street)
)
INSERT INTO er.address_mention (
    mention_id, source_sat, parent_hk, load_dts, valid_to, record_source,
    street, house_number, box, postcode, city, street_key, number_std, box_std, building_key)
SELECT md5(sat || '|' || hk || '|' || load_dts::text)::char(32), sat, hk, load_dts, valid_to,
       record_source, street, house_number, box, postcode, city, skey, num, bx,
       CASE WHEN pc IS NOT NULL AND skey IS NOT NULL AND num IS NOT NULL
            THEN pc || '|' || skey || '|' || num END
FROM std;

-- A building's units = the boxes seen there. A mention without box is a house when the
-- building never shows a box, otherwise its unit is unknown (forgotten box).
WITH units AS (
    SELECT building_key, count(DISTINCT box_std) AS n_units
    FROM er.address_mention WHERE building_key IS NOT NULL GROUP BY building_key
)
UPDATE er.address_mention m
SET building_id = md5(m.building_key)::char(32),
    unit_key = CASE
        WHEN m.box_std IS NOT NULL THEN m.building_key || '|' || m.box_std
        WHEN u.n_units = 0 THEN m.building_key || '|'
    END
FROM units u
WHERE u.building_key = m.building_key;

UPDATE er.address_mention SET address_id = md5(unit_key)::char(32) WHERE unit_key IS NOT NULL;

INSERT INTO er.building (building_id, building_key, postcode, street_key, house_number,
                         n_units, n_mentions)
SELECT building_id, building_key, split_part(building_key, '|', 1),
       split_part(building_key, '|', 2), split_part(building_key, '|', 3),
       count(DISTINCT box_std), count(*)
FROM er.address_mention WHERE building_id IS NOT NULL
GROUP BY building_id, building_key;

INSERT INTO er.address (address_id, unit_key, building_id, box, label, n_mentions)
SELECT address_id, unit_key, building_id, max(box_std),
       mode() WITHIN GROUP (ORDER BY concat_ws(' ', street, house_number, postcode)),
       count(*)
FROM er.address_mention WHERE address_id IS NOT NULL
GROUP BY address_id, unit_key, building_id;
