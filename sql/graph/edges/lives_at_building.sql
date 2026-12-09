-- (Person)-[:LIVES_AT {since, until, sources, n_mentions}]->(Building)
--
-- The mentions lives_at_address.sql cannot use: no box in a multi-unit building, so the
-- dwelling is unknown and only the building is (G12). Same aggregation as LIVES_AT -> Address,
-- per (person, building). A person can have both kinds of edge (one source gives the box,
-- another forgets it).
SELECT x.person_id                                   AS src,
       m.building_id                                 AS dst,
       min(m.load_dts)::date                         AS since,
       CASE WHEN bool_or(m.valid_to IS NULL) THEN NULL
            ELSE max(m.valid_to)::date END           AS until,
       array_agg(DISTINCT m.record_source ORDER BY m.record_source) AS sources,
       count(*)                                      AS n_mentions
FROM er.address_mention m
JOIN er.person_xref x ON x.party_hk = m.parent_hk
WHERE m.source_sat IN ('sat_party_pa', 'sat_party_cl', 'sat_party_crm')
  AND m.address_id IS NULL
  AND m.building_id IS NOT NULL
GROUP BY x.person_id, m.building_id
ORDER BY src, dst
