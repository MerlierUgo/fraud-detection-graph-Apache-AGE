-- (Broker)-[:BROKER_COMPANY]->(LegalParty): the company (BCE) behind a broker code (G13).
SELECT DISTINCT b.broker_code AS src,
                c.bce_number  AS dst
FROM raw_vault.link_broker_company l
JOIN raw_vault.hub_broker b ON b.broker_hk = l.broker_hk
JOIN er.company c           ON c.company_hk = l.company_hk
ORDER BY src, dst
