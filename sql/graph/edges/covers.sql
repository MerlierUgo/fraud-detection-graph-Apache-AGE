-- (Policy)-[:COVERS]->(Vehicle), vehicles resolved by ER (one node per car, whatever plate).
SELECT DISTINCT p.policy_number AS src,
                x.vehicle_id    AS dst
FROM raw_vault.link_policy_vehicle l
JOIN er.vehicle_xref x      ON x.vehicle_hk = l.vehicle_hk
JOIN raw_vault.hub_policy p ON p.policy_hk = l.policy_hk
ORDER BY src, dst
