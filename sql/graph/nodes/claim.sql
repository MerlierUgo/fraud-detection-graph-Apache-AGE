-- Claim: current state of CLAIMS_SYS + latest FRISS score. Garage and expert are parties
-- (INVOLVED_IN with role repairer / expert), resolved by ER (er.claim_garage, er.claim_expert).
SELECT h.claim_number,
       c.incident_type,
       c.occurrence_date AS loss_date,
       c.report_date,
       c.occurrence_postcode,
       c.amount_claimed,
       c.amount_paid,
       c.severity,
       c.status,
       c.closing_date,
       f.friss_score,
       string_to_array(f.friss_alerts, ';') AS friss_alerts
FROM raw_vault.hub_claim h
LEFT JOIN biz_vault.sat_claim_cl_current c ON c.claim_hk = h.claim_hk
LEFT JOIN biz_vault.sat_claim_friss_current f ON f.claim_hk = h.claim_hk
ORDER BY h.claim_number
