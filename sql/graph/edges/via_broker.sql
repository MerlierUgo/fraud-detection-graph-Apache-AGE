-- (Application)-[:VIA_BROKER]->(Broker). No edge for a direct application (D5).
SELECT DISTINCT h.application_id AS src,
                b.broker_code    AS dst
FROM raw_vault.link_application_broker l
JOIN raw_vault.hub_application h ON h.application_hk = l.application_hk
JOIN raw_vault.hub_broker b      ON b.broker_hk = l.broker_hk
ORDER BY src, dst
