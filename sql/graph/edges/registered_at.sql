-- (LegalParty)-[:REGISTERED_AT {since, until}]->(Address): registered office from Graydon,
-- resolved by er like any other address. Same aggregation as LIVES_AT. A company address
-- known only to the building would need a Building variant: none in the data today (all
-- Graydon addresses resolve to a dwelling), so there is no such spec (G12).
SELECT c.bce_number                                  AS src,
       m.address_id                                  AS dst,
       min(m.load_dts)::date                         AS since,
       CASE WHEN bool_or(m.valid_to IS NULL) THEN NULL
            ELSE max(m.valid_to)::date END           AS until
FROM er.address_mention m
JOIN er.company c ON c.company_hk = m.parent_hk
WHERE m.source_sat = 'sat_company_graydon'
  AND m.address_id IS NOT NULL
GROUP BY c.bce_number, m.address_id
ORDER BY src, dst
