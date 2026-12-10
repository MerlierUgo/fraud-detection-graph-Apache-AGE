-- (Broker)-[:PLACED]->(Policy). No edge for a direct sale (no link row, D5).
SELECT DISTINCT b.broker_code   AS src,
                p.policy_number AS dst
FROM raw_vault.link_policy_broker l
JOIN raw_vault.hub_policy p ON p.policy_hk = l.policy_hk
JOIN raw_vault.hub_broker b ON b.broker_hk = l.broker_hk
ORDER BY src, dst
