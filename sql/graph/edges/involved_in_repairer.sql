-- (LegalParty)-[:INVOLVED_IN {role: 'repairer', method}]->(Claim): the garage of a claim
-- is a company (G9). er.claim_garage resolves it by BCE when the handler typed it,
-- otherwise by the garage name when exactly one Graydon name matches
-- (docs/entity_resolution.md, E11). `method` (bce | name) says how far to trust the edge.
SELECT c.bce_number   AS src,
       h.claim_number AS dst,
       'repairer'     AS role,
       g.method
FROM er.claim_garage g
JOIN raw_vault.hub_claim h ON h.claim_hk = g.claim_hk
JOIN er.company c          ON c.company_hk = g.company_hk
ORDER BY src, dst
