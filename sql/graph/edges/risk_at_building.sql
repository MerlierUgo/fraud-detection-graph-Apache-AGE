-- (Policy)-[:RISK_AT {since, until}]->(Building): insured address known to the building only
-- (box forgotten in a multi-unit building, G12). Same aggregation as risk_at_address.sql.
SELECT p.policy_number                               AS src,
       m.building_id                                 AS dst,
       min(m.load_dts)::date                         AS since,
       CASE WHEN bool_or(m.valid_to IS NULL) THEN NULL
            ELSE max(m.valid_to)::date END           AS until
FROM er.address_mention m
JOIN raw_vault.hub_policy p ON p.policy_hk = m.parent_hk
WHERE m.source_sat = 'sat_policy_pa'
  AND m.address_id IS NULL
  AND m.building_id IS NOT NULL
GROUP BY p.policy_number, m.building_id
ORDER BY src, dst
