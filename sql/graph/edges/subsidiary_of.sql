-- (LegalParty)-[:SUBSIDIARY_OF {pct}]->(LegalParty): subsidiary -> parent, from Graydon
-- shareholders (G16). In link_company_owner_company, owner_company_hk is the SHAREHOLDER
-- (the parent) and company_hk the company it owns (sql/raw_vault/02_links.sql).
-- Person shareholders are not in the graph (v2 spec): persons link to companies through
-- DIRECTOR_OF only. `since` / `until` arrive with dated Graydon shareholdings (v2, lot 1).
SELECT c.bce_number AS src,
       o.bce_number AS dst,
       max(s.pct)   AS pct
FROM raw_vault.link_company_owner_company l
JOIN er.company o ON o.company_hk = l.owner_company_hk
JOIN er.company c ON c.company_hk = l.company_hk
LEFT JOIN biz_vault.sat_company_owner_company_graydon_current s
       ON s.company_owner_company_hk = l.company_owner_company_hk
GROUP BY c.bce_number, o.bce_number
ORDER BY src, dst
