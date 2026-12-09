-- =============================================================================
-- ER step 5: companies, garages of claims, experts.
-- =============================================================================
TRUNCATE er.company, er.claim_garage, er.expert, er.claim_expert;

-- Companies are keyed by their BCE since the raw vault (hub_company): resolution is done.
-- Name and registered office come from Graydon when it knows the company.
INSERT INTO er.company (company_hk, bce, name, name_std, building_id)
SELECT h.company_hk, h.bce, g.company_name, er.std_company_name(g.company_name), a.building_id
FROM raw_vault.hub_company h
LEFT JOIN biz_vault.sat_company_graydon_current g ON g.company_hk = h.company_hk
LEFT JOIN er.address_mention a
       ON a.parent_hk = h.company_hk AND a.source_sat = 'sat_company_graydon'
      AND a.valid_to IS NULL;

-- Garage of a claim: the BCE when the handler typed it (raw vault link), otherwise the
-- garage name compared with Graydon names without legal form, only when exactly one
-- company carries that name (an ambiguous name is left unresolved rather than guessed).
INSERT INTO er.claim_garage (claim_hk, company_hk, method)
SELECT claim_hk, company_hk, 'bce' FROM raw_vault.link_claim_garage
UNION ALL
SELECT c.claim_hk, min(co.company_hk), 'name'
FROM biz_vault.sat_claim_cl_current c
JOIN er.company co ON co.name_std = er.std_company_name(c.garage_name)
WHERE c.garage_name IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM raw_vault.link_claim_garage l WHERE l.claim_hk = c.claim_hk)
GROUP BY c.claim_hk
HAVING count(DISTINCT co.company_hk) = 1;

-- Experts: "D. Navez" | "NAVEZ Danièle" | "Danièle Navez" -> key "NAVEZ|D".
WITH e AS (
    SELECT claim_hk, expert_name, er.f_unaccent(trim(expert_name)) AS n
    FROM biz_vault.sat_claim_cl_current WHERE expert_name IS NOT NULL
),
parsed AS (
    SELECT claim_hk, expert_name,
        CASE
            WHEN n ~ '^[A-Za-z]\.\s'                       -- "D. Navez"
                THEN substr(n, 4)
            WHEN n ~ '^([A-Z''-]+\s+)+[A-Z][a-z]'          -- "DE NEVE Fien"
                THEN (regexp_match(n, '^((?:[A-Z''-]+\s+)+)[A-Z][a-z]'))[1]
            ELSE substr(n, length(split_part(n, ' ', 1)) + 2)  -- "Fien De Neve"
        END AS last_name,
        CASE
            WHEN n ~ '^[A-Za-z]\.\s' THEN left(n, 1)
            WHEN n ~ '^([A-Z''-]+\s+)+[A-Z][a-z]'
                THEN (regexp_match(n, '([A-Z][a-z][^ ]*)$'))[1]
            ELSE split_part(n, ' ', 1)
        END AS first_name
    FROM e
),
keyed AS (
    SELECT claim_hk, expert_name,
           er.std_name(last_name) || '|' || left(er.std_name(first_name), 1) AS name_key
    FROM parsed
)
, ins AS (
    INSERT INTO er.expert (expert_id, name_key, label, n_claims)
    SELECT md5(name_key)::char(32), name_key,
           mode() WITHIN GROUP (ORDER BY expert_name), count(*)
    FROM keyed WHERE name_key IS NOT NULL GROUP BY name_key
)
INSERT INTO er.claim_expert (claim_hk, expert_id)
SELECT claim_hk, md5(name_key)::char(32) FROM keyed WHERE name_key IS NOT NULL;
