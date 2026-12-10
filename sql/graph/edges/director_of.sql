-- (Person)-[:DIRECTOR_OF {mandate, since}]->(LegalParty), from Graydon (G16).
-- One edge per (person, company, mandate): two director mentions resolved to the same
-- person collapse, keeping the earliest start date. `until` arrives with the dated
-- Graydon mandates (v2, lot 1).
SELECT x.person_id       AS src,
       c.bce_number      AS dst,
       s.role            AS mandate,
       min(s.start_date) AS since
FROM raw_vault.link_company_director l
JOIN er.person_xref x ON x.party_hk = l.party_hk
JOIN er.company c     ON c.company_hk = l.company_hk
LEFT JOIN biz_vault.sat_company_director_graydon_current s
       ON s.company_director_hk = l.company_director_hk
GROUP BY x.person_id, c.bce_number, s.role
ORDER BY src, dst, mandate
