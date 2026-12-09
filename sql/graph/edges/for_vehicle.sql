-- (Application)-[:FOR_VEHICLE]->(Vehicle): the car of a motor application, resolved by er.
SELECT DISTINCT h.application_id AS src,
                x.vehicle_id     AS dst
FROM raw_vault.link_application_vehicle l
JOIN er.vehicle_xref x            ON x.vehicle_hk = l.vehicle_hk
JOIN raw_vault.hub_application h  ON h.application_hk = l.application_hk
ORDER BY src, dst
