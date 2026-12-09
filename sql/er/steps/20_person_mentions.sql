-- =============================================================================
-- ER step 2: person mentions, standardised, one row per hub_party key.
-- Company parties of POLICY_ADMIN (party_type C) are companies, not persons: excluded.
-- =============================================================================
TRUNCATE er.person_mention;

WITH m AS (
    SELECT party_hk, record_source, first_name, last_name, birth_date, gender, phone, email,
           postcode
    FROM biz_vault.sat_party_pa_current WHERE party_type = 'P'
    UNION ALL
    SELECT party_hk, record_source, first_name, last_name, birth_date, NULL, phone, NULL,
           postcode
    FROM biz_vault.sat_party_cl_current
    UNION ALL
    SELECT party_hk, record_source, first_name, last_name, birth_date, NULL, phone, email,
           postcode
    FROM biz_vault.sat_party_crm_current
    UNION ALL
    SELECT party_hk, record_source, first_name, last_name, birth_date, NULL, NULL, NULL, NULL
    FROM biz_vault.sat_party_graydon_dir_current
    UNION ALL
    -- Graydon gives person shareholders as one "First Last" string
    SELECT party_hk, record_source, split_part(holder_name, ' ', 1),
           substr(holder_name, length(split_part(holder_name, ' ', 1)) + 2),
           holder_birth_date, NULL, NULL, NULL, NULL
    FROM biz_vault.sat_party_graydon_sh_current
    UNION ALL
    SELECT party_hk, record_source, first_name, last_name, birth_date, NULL, NULL, NULL,
           postcode
    FROM biz_vault.sat_party_rsr_current
),
addr AS (
    SELECT parent_hk,
           array_agg(DISTINCT address_id) FILTER (WHERE address_id IS NOT NULL) AS address_ids,
           array_agg(DISTINCT building_id) FILTER (WHERE building_id IS NOT NULL) AS building_ids
    FROM er.address_mention
    WHERE source_sat IN ('sat_party_pa', 'sat_party_cl', 'sat_party_crm')
    GROUP BY parent_hk
),
roles AS (
    SELECT party_hk, array_agg(DISTINCT role ORDER BY role) AS roles
    FROM raw_vault.link_claim_party GROUP BY party_hk
)
INSERT INTO er.person_mention (
    party_hk, key_domain, party_key, record_source, first_name, last_name, birth_date, gender,
    phone, email, postcode, address_ids, building_ids, roles)
SELECT m.party_hk, h.key_domain, h.party_key, m.record_source,
       er.std_name(m.first_name), er.std_name(m.last_name), m.birth_date, m.gender,
       er.std_phone(m.phone), er.std_email(m.email), trim(m.postcode),
       coalesce(a.address_ids, '{}'), coalesce(a.building_ids, '{}'), coalesce(r.roles, '{}')
FROM m
JOIN raw_vault.hub_party h ON h.party_hk = m.party_hk
LEFT JOIN addr a ON a.parent_hk = m.party_hk
LEFT JOIN roles r ON r.party_hk = m.party_hk;
