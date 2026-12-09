-- Building = er.building: postcode + street (language-independent key) + house number
-- (docs/entity_resolution.md, E4). The level above Address (dwelling = building + box).
-- street_key is not readable (Brussels keys are register ids such as BXL00043), so `label`
-- is the most frequent label of the building's dwellings (every building has at least one;
-- an Address label never contains the box).
SELECT b.building_id,
       l.label,
       b.postcode,
       b.house_number,
       b.n_units,
       b.n_mentions
FROM er.building b
LEFT JOIN (
    SELECT building_id, mode() WITHIN GROUP (ORDER BY label) AS label
    FROM er.address
    GROUP BY building_id
) l ON l.building_id = b.building_id
ORDER BY b.building_id
