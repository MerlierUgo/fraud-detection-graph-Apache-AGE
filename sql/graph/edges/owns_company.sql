-- (Company)-[:OWNS {pct}]->(Company): company shareholder, from Graydon (G16).
-- In link_company_owner_company, owner_company_hk is the SHAREHOLDER and company_hk the
-- company it owns (sql/raw_vault/02_links.sql): the edge goes owner -> owned.
SELECT o.bce       AS src,
       c.bce       AS dst,
       max(s.pct)  AS pct
FROM raw_vault.link_company_owner_company l
JOIN er.company o ON o.company_hk = l.owner_company_hk
JOIN er.company c ON c.company_hk = l.company_hk
LEFT JOIN biz_vault.sat_company_owner_company_graydon_current s
       ON s.company_owner_company_hk = l.company_owner_company_hk
GROUP BY o.bce, c.bce
ORDER BY src, dst
