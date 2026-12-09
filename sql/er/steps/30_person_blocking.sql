-- =============================================================================
-- ER step 3: blocking. Comparing every person mention with every other one would mean
-- ~80 million pairs (12,800^2 / 2). Blocking keeps only pairs sharing at least one cheap
-- key. A pair no block proposes can NEVER be matched, whatever the rules: the evaluation
-- reports "blocking recall" separately for that reason.
--
-- Phonetic keys (double metaphone) absorb typos and spelling variants: PEETERS = PIETERS.
-- Blocks larger than 50 mentions (very common names) are skipped: they would produce
-- thousands of mostly useless pairs; other keys (phone, address) still cover them.
-- =============================================================================
TRUNCATE er.person_candidate;

WITH p AS (
    SELECT party_hk, birth_date, phone, email, postcode, building_ids,
           er.dmetaphone(last_name) AS ml, er.dmetaphone(first_name) AS mf,
           left(first_name, 1) AS fi
    FROM er.person_mention
),
keys AS (
    -- same birth date, similar last name
    SELECT party_hk, 'DOB_LAST' AS block, birth_date || '|' || ml AS k FROM p
    WHERE birth_date IS NOT NULL AND ml <> ''
    UNION ALL  -- same birth date, similar first name (typo in the last name)
    SELECT party_hk, 'DOB_FIRST', birth_date || '|' || mf FROM p
    WHERE birth_date IS NOT NULL AND mf <> ''
    UNION ALL  -- same birth date, same two names in any order (first / last swapped)
    SELECT party_hk, 'DOB_NAMES', birth_date || '|' || least(ml, mf) || '|' || greatest(ml, mf)
    FROM p WHERE birth_date IS NOT NULL AND ml <> '' AND mf <> ''
    UNION ALL
    SELECT party_hk, 'PHONE', phone FROM p WHERE phone IS NOT NULL
    UNION ALL
    SELECT party_hk, 'EMAIL', email FROM p WHERE email IS NOT NULL
    UNION ALL  -- same building, similar last name (witnesses: no birth date)
    SELECT party_hk, 'BUILDING_LAST', b || '|' || ml FROM p, unnest(building_ids) AS b
    WHERE ml <> ''
    UNION ALL  -- same postcode, similar name (no birth date, address not resolved)
    SELECT party_hk, 'POSTCODE_NAME', postcode || '|' || ml || '|' || fi FROM p
    WHERE postcode IS NOT NULL AND ml <> '' AND fi IS NOT NULL
    UNION ALL  -- similar names only (external registers: Graydon, RSR, no address)
    SELECT party_hk, 'NAMES', least(ml, mf) || '|' || greatest(ml, mf) FROM p
    WHERE ml <> '' AND mf <> ''
),
blocks AS (
    SELECT block, k, array_agg(party_hk ORDER BY party_hk) AS members
    FROM (SELECT DISTINCT party_hk, block, k FROM keys) d
    GROUP BY block, k
    HAVING count(*) BETWEEN 2 AND 50
)
INSERT INTO er.person_candidate (party_hk_1, party_hk_2, blocks)
SELECT a, b, array_agg(DISTINCT block ORDER BY block)
FROM blocks, unnest(members) WITH ORDINALITY x(a, i), unnest(members) WITH ORDINALITY y(b, j)
WHERE i < j
GROUP BY a, b;
