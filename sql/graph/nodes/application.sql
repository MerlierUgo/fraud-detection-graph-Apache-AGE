-- Application = one request for a policy in CRM_APPS (hub_application + current satellite):
-- accepted ones lead to a policy (RESULTED_IN), refused ones stay alone. declared_claims_5y
-- is what the applicant declared, not what the graph knows.
SELECT h.application_id AS application_number,
       s.application_date,
       s.product,
       s.declared_claims_5y,
       s.status,
       s.decision_date,
       s.decision_reason
FROM raw_vault.hub_application h
LEFT JOIN biz_vault.sat_application_crm_current s ON s.application_hk = h.application_hk
ORDER BY h.application_id
