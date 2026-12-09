-- Address = one dwelling (er.address: building + box). building_id is kept as a property so
-- that delivery 1 can already group dwellings of one building; delivery 2 adds the
-- Building node and the IN_BUILDING edge.
SELECT a.address_id,
       a.label,
       a.box,
       a.building_id,
       b.postcode,
       b.n_units AS building_units,
       a.n_mentions
FROM er.address a
JOIN er.building b ON b.building_id = a.building_id
ORDER BY a.address_id
