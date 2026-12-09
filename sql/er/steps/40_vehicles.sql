-- =============================================================================
-- ER step 4 (SQL part): vehicle mentions and blocking. The pair decisions are taken in
-- Python by er/vehicle_rules.py (worked example of the same contract as person rules).
-- =============================================================================
TRUNCATE er.vehicle_mention, er.vehicle_candidate;

-- Context: the policy each vehicle mention belongs to, through the raw vault links:
-- PA insured vehicle, CRM vehicle of an accepted application, CL vehicle of the insured.
WITH pol AS (
    SELECT vehicle_hk, policy_hk FROM raw_vault.link_policy_vehicle
    UNION
    SELECT av.vehicle_hk, ap.policy_hk
    FROM raw_vault.link_application_vehicle av
    JOIN raw_vault.link_application_policy ap USING (application_hk)
    UNION
    SELECT cv.vehicle_hk, cp.policy_hk
    FROM raw_vault.link_claim_vehicle cv
    JOIN raw_vault.link_claim_policy cp USING (claim_hk)
    WHERE cv.role = 'insured'
),
pols AS (
    SELECT vehicle_hk, array_agg(policy_hk ORDER BY policy_hk) AS policy_hks
    FROM pol GROUP BY vehicle_hk
)
INSERT INTO er.vehicle_mention
    (vehicle_hk, key_domain, record_source, plate, vin, make, model, policy_hks)
SELECT h.vehicle_hk, h.key_domain, s.record_source, s.plate_std, s.vin_std, s.make, s.model,
       coalesce(p.policy_hks, '{}')
FROM raw_vault.hub_vehicle h
JOIN biz_vault.csat_vehicle_std s ON s.vehicle_hk = h.vehicle_hk
LEFT JOIN pols p ON p.vehicle_hk = h.vehicle_hk;

-- A typo changes one character of a 17-character VIN: one of its two halves survives.
WITH keys AS (
    SELECT vehicle_hk, 'VIN' AS block, vin AS k FROM er.vehicle_mention WHERE vin IS NOT NULL
    UNION ALL
    SELECT vehicle_hk, 'VIN_HEAD', left(vin, 9) FROM er.vehicle_mention WHERE vin IS NOT NULL
    UNION ALL
    SELECT vehicle_hk, 'VIN_TAIL', right(vin, 8) FROM er.vehicle_mention WHERE vin IS NOT NULL
    UNION ALL
    SELECT vehicle_hk, 'PLATE', plate FROM er.vehicle_mention WHERE plate IS NOT NULL
),
blocks AS (
    SELECT block, k, array_agg(vehicle_hk ORDER BY vehicle_hk) AS members
    FROM (SELECT DISTINCT vehicle_hk, block, k FROM keys) d
    GROUP BY block, k
    HAVING count(*) BETWEEN 2 AND 50
)
INSERT INTO er.vehicle_candidate (vehicle_hk_1, vehicle_hk_2, blocks)
SELECT a, b, array_agg(DISTINCT block ORDER BY block)
FROM blocks, unnest(members) WITH ORDINALITY x(a, i), unnest(members) WITH ORDINALITY y(b, j)
WHERE i < j
GROUP BY a, b;
