-- (Address)-[:IN_BUILDING]->(Building): every dwelling belongs to exactly one building (G12).
SELECT a.address_id  AS src,
       a.building_id AS dst
FROM er.address a
ORDER BY src
