-- (Person)-[:OWNS {pct}]->(Company): person shareholder, from Graydon (G16).
-- Direction = owner -> owned. One edge per (person, company): max(pct), not sum, so two
-- mentions of one shareholder resolved to the same person do not double the share.
SELECT x.person_id AS src,
       c.bce       AS dst,
       max(s.pct)  AS pct
FROM raw_vault.link_company_owner_person l
JOIN er.person_xref x ON x.party_hk = l.party_hk
JOIN er.company c     ON c.company_hk = l.company_hk
LEFT JOIN biz_vault.sat_company_owner_person_graydon_current s
       ON s.company_owner_person_hk = l.company_owner_person_hk
GROUP BY x.person_id, c.bce
ORDER BY src, dst
