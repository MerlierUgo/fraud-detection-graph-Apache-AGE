-- (Claim)-[:INVOLVES_VEHICLE {role}]->(Vehicle), role = insured | third_party.
SELECT DISTINCT c.claim_number AS src,
                x.vehicle_id   AS dst,
                l.role
FROM raw_vault.link_claim_vehicle l
JOIN er.vehicle_xref x     ON x.vehicle_hk = l.vehicle_hk
JOIN raw_vault.hub_claim c ON c.claim_hk = l.claim_hk
ORDER BY src, dst, role
