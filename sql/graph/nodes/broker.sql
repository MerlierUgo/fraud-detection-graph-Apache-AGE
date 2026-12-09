-- Broker = one broker code of POLICY_ADMIN (hub_broker), with its FSMA registration.
-- A broker has its own business key, so it is its own node (G13); the company behind it
-- (directors, shareholders, Graydon profile) is reached through BROKER_COMPANY.
SELECT h.broker_code,
       s.broker_name,
       s.fsma_number
FROM raw_vault.hub_broker h
LEFT JOIN biz_vault.sat_broker_pa_current s ON s.broker_hk = h.broker_hk
ORDER BY h.broker_code
