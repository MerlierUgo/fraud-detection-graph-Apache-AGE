-- Vehicle = one ER cluster (er.vehicle): the VIN decides, a car keeps its node across
-- plate changes (all plates seen are kept), which is what VEHICLE_MULTI_CLAIM needs.
SELECT v.vehicle_id,
       v.vin,
       v.plates,
       v.make,
       v.model,
       v.n_mentions
FROM er.vehicle v
ORDER BY v.vehicle_id
