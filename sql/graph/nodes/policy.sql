-- Policy: current state in POLICY_ADMIN. The risk address of a home policy is an edge
-- (RISK_AT), not a property: it must be shareable with the persons living there.
-- Property names follow the v2 spec (inception_date, cancellation_reason).
SELECT h.policy_number,
       s.product,
       s.start_date         AS inception_date,
       s.end_date,
       s.status,
       s.termination_reason AS cancellation_reason,
       s.annual_premium
FROM raw_vault.hub_policy h
LEFT JOIN biz_vault.sat_policy_pa_current s ON s.policy_hk = h.policy_hk
ORDER BY h.policy_number
