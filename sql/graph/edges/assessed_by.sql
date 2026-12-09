-- (Claim)-[:ASSESSED_BY]->(Expert): the assessor named in CLAIMS_SYS, resolved by er.
SELECT h.claim_number AS src,
       e.expert_id    AS dst
FROM er.claim_expert e
JOIN raw_vault.hub_claim h ON h.claim_hk = e.claim_hk
ORDER BY src
