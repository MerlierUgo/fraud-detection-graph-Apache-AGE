-- (Policy)-[:RISK_AT {since, until}]->(Address): the insured dwelling of a home policy.
-- Same aggregation as LIVES_AT (see lives_at_address.sql).
SELECT p.policy_number                               AS src,
       m.address_id                                  AS dst,
       min(m.load_dts)::date                         AS since,
       CASE WHEN bool_or(m.valid_to IS NULL) THEN NULL
            ELSE max(m.valid_to)::date END           AS until
FROM er.address_mention m
JOIN raw_vault.hub_policy p ON p.policy_hk = m.parent_hk
WHERE m.source_sat = 'sat_policy_pa'
  AND m.address_id IS NOT NULL
GROUP BY p.policy_number, m.address_id
ORDER BY src, dst
