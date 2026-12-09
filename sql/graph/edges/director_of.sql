-- (Person)-[:DIRECTOR_OF {role, start_date}]->(Company), from Graydon (G16).
-- One edge per (person, company, role): two director mentions resolved to the same person
-- collapse, keeping the earliest start_date.
SELECT x.person_id       AS src,
       c.bce             AS dst,
       s.role,
       min(s.start_date) AS start_date
FROM raw_vault.link_company_director l
JOIN er.person_xref x ON x.party_hk = l.party_hk
JOIN er.company c     ON c.company_hk = l.company_hk
LEFT JOIN biz_vault.sat_company_director_graydon_current s
       ON s.company_director_hk = l.company_director_hk
GROUP BY x.person_id, c.bce, s.role
ORDER BY src, dst, role
