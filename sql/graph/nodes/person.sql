-- Person = one entity-resolution cluster (er.person), not a source record: the graph only
-- ever shows resolved persons (docs/graph_model.md, G3).
-- RSR: the person is listed in the special-risks register when one of its mentions comes
-- from the RSR domain (resolved by ER like any other system).
-- Claims experts (er.expert) are persons too (G13 revised): they join claims through
-- INVOLVED_IN {role: 'expert'}. Their key gets the prefix EXP- so that it can never collide
-- with an ER person_id; domains = {EXPERT} tells them apart.
SELECT p.person_id,
       p.first_name,
       p.last_name,
       p.birth_date,
       p.n_mentions,
       p.domains,
       rsr.person_id IS NOT NULL AS rsr_listed,
       rsr.registration_date     AS rsr_registration_date
FROM er.person p
LEFT JOIN (
    SELECT x.person_id, min(s.registration_date) AS registration_date
    FROM er.person_xref x
    JOIN biz_vault.sat_party_rsr_current s ON s.party_hk = x.party_hk
    GROUP BY x.person_id
) rsr ON rsr.person_id = p.person_id
UNION ALL
SELECT 'EXP-' || e.expert_id,
       split_part(e.name_key, '|', 2),  -- initial only: CLAIMS_SYS rarely spells it out
       split_part(e.name_key, '|', 1),
       NULL,
       NULL,
       ARRAY['EXPERT'],
       false,
       NULL
FROM er.expert e
ORDER BY 1
