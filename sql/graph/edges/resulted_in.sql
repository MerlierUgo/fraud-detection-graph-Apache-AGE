-- (Application)-[:RESULTED_IN]->(Policy): an accepted application and the policy it created.
-- Refused applications have no such edge (no link row, D5).
SELECT DISTINCT h.application_id AS src,
                p.policy_number  AS dst
FROM raw_vault.link_application_policy l
JOIN raw_vault.hub_application h ON h.application_hk = l.application_hk
JOIN raw_vault.hub_policy p      ON p.policy_hk = l.policy_hk
ORDER BY src, dst
