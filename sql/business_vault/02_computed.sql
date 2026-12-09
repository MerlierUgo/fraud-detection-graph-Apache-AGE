-- =============================================================================
-- Business vault: computed satellites (business rules applied to raw data).
--
-- The raw vault stores what the sources said; standardisation is a business rule, so it
-- lives here, recomputable at any time if the rule changes. Views: always in line with
-- the raw vault. Person / address standardisation belongs to entity resolution (phase 3).
-- =============================================================================

-- Vehicle identifiers standardised across the 3 systems: plates and VINs written
-- '1-ABC-123', '1ABC123', '1 abc 123' compare equal once reduced to upper alphanumerics.
-- vin_std of 17 characters only (anything else is unusable as an identifier).
CREATE OR REPLACE VIEW biz_vault.csat_vehicle_std AS
WITH v AS (
    SELECT vehicle_hk, record_source, plate, vin, make, model FROM biz_vault.sat_vehicle_pa_current
    UNION ALL
    SELECT vehicle_hk, record_source, plate, vin, make, model FROM biz_vault.sat_vehicle_cl_current
    UNION ALL
    SELECT vehicle_hk, record_source, plate, vin, NULL, NULL FROM biz_vault.sat_vehicle_crm_current
)
SELECT
    vehicle_hk,
    record_source,
    NULLIF(upper(regexp_replace(plate, '[^A-Za-z0-9]', '', 'g')), '') AS plate_std,
    CASE WHEN length(regexp_replace(vin, '[^A-Za-z0-9]', '', 'g')) = 17
         THEN upper(regexp_replace(vin, '[^A-Za-z0-9]', '', 'g')) END  AS vin_std,
    upper(make)  AS make,
    upper(model) AS model
FROM v;
