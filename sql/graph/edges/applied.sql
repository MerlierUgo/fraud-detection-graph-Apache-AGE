-- (Person)-[:APPLIED]->(Application): the applicant, as resolved by er. An applicant who
-- altered their identity may land on a different Person than their earlier self; when the
-- rules hesitated, the two are joined by POSSIBLY_SAME (G14).
SELECT DISTINCT x.person_id      AS src,
                h.application_id AS dst
FROM raw_vault.link_application_party l
JOIN er.person_xref x             ON x.party_hk = l.party_hk
JOIN raw_vault.hub_application h  ON h.application_hk = l.application_hk
ORDER BY src, dst
