-- (Person)-[:LIVES_AT {since, until, sources, n_mentions}]->(Address)
--
-- er.address_mention has one row per address per satellite version (monthly extracts), with
-- load_dts / valid_to. Aggregated per (person, dwelling):
--   since  = first extract that shows this address for any mention of the person. The first
--            extract (oldest load_dts) holds the stock: there `since` means "already there".
--   until  = NULL while at least one source still gives this address as the latest one;
--            otherwise the extract date at which the last source replaced it.
-- Dates are month-end extract dates, not move-in dates (docs/graph_model.md, G5).
-- Mentions without a known dwelling (box forgotten in a multi-unit building) only have a
-- building_id: they become LIVES_AT -> Building (lives_at_building.sql, G12).
SELECT x.person_id                                   AS src,
       m.address_id                                  AS dst,
       min(m.load_dts)::date                         AS since,
       CASE WHEN bool_or(m.valid_to IS NULL) THEN NULL
            ELSE max(m.valid_to)::date END           AS until,
       array_agg(DISTINCT m.record_source ORDER BY m.record_source) AS sources,
       count(*)                                      AS n_mentions
FROM er.address_mention m
JOIN er.person_xref x ON x.party_hk = m.parent_hk
WHERE m.source_sat IN ('sat_party_pa', 'sat_party_cl', 'sat_party_crm')
  AND m.address_id IS NOT NULL
GROUP BY x.person_id, m.address_id
ORDER BY src, dst
