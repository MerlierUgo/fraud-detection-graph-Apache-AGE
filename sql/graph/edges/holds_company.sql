-- (LegalParty)-[:HOLDS]->(Policy): policies whose holder is a company (party_type 'C' in
-- POLICY_ADMIN). The holder party carries a BCE, linked to the company by
-- link_party_company. With holds_person.sql, every policy has exactly one HOLDS edge.
SELECT DISTINCT c.bce_number    AS src,
                p.policy_number AS dst
FROM raw_vault.link_policy_holder l
JOIN raw_vault.link_party_company pc ON pc.party_hk = l.party_hk
JOIN er.company c                    ON c.company_hk = pc.company_hk
JOIN raw_vault.hub_policy p          ON p.policy_hk = l.policy_hk
ORDER BY src, dst
