-- (Person)-[:INVOLVED_IN {role}]->(Claim). One edge per (person, claim, role): the same
-- person can be claimant AND driver of one claim. DISTINCT: two mentions of one person
-- (typos in CLAIMS_SYS) collapse into one edge once resolved.
-- Roles follow the v2 spec: CLAIMS_SYS says 'insured', the graph says 'claimant'.
-- Second part: the claims expert, a Person with an EXP- key (see nodes/person.sql).
SELECT DISTINCT x.person_id   AS src,
                h.claim_number AS dst,
                CASE l.role WHEN 'insured' THEN 'claimant' ELSE l.role END AS role
FROM raw_vault.link_claim_party l
JOIN er.person_xref x     ON x.party_hk = l.party_hk
JOIN raw_vault.hub_claim h ON h.claim_hk = l.claim_hk
UNION ALL
SELECT 'EXP-' || e.expert_id,
       h.claim_number,
       'expert'
FROM er.claim_expert e
JOIN raw_vault.hub_claim h ON h.claim_hk = e.claim_hk
ORDER BY src, dst, role
