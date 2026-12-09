-- (Claim)-[:ON_POLICY]->(Policy)
SELECT DISTINCT c.claim_number  AS src,
                p.policy_number AS dst
FROM raw_vault.link_claim_policy l
JOIN raw_vault.hub_claim c  ON c.claim_hk = l.claim_hk
JOIN raw_vault.hub_policy p ON p.policy_hk = l.policy_hk
ORDER BY src, dst
