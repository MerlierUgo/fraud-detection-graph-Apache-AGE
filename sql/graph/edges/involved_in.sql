-- (Person)-[:INVOLVED_IN {role}]->(Claim). One edge per (person, claim, role): the same
-- person can be insured AND driver of one claim. DISTINCT: two mentions of one person
-- (typos in CLAIMS_SYS) collapse into one edge once resolved.
SELECT DISTINCT x.person_id   AS src,
                h.claim_number AS dst,
                l.role
FROM raw_vault.link_claim_party l
JOIN er.person_xref x     ON x.party_hk = l.party_hk
JOIN raw_vault.hub_claim h ON h.claim_hk = l.claim_hk
ORDER BY src, dst, role
