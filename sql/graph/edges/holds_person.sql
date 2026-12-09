-- (Person)-[:HOLDS]->(Policy). Company holders (party_type 'C') are not persons: they are
-- not in er.person_xref and get their own HOLDS spec (Company -> Policy) in delivery 2.
SELECT DISTINCT x.person_id     AS src,
                p.policy_number AS dst
FROM raw_vault.link_policy_holder l
JOIN er.person_xref x       ON x.party_hk = l.party_hk
JOIN raw_vault.hub_policy p ON p.policy_hk = l.policy_hk
ORDER BY src, dst
