-- Company = one BCE number (er.company, resolved in the raw vault: D3, E11) + its Graydon
-- profile. One node per BCE whatever the role(s) the company plays: policy holder, garage
-- (REPAIRED_BY, G9), broker's company (BROKER_COMPANY), shareholder (OWNS).
-- The registered address is an edge (REGISTERED_AT), not a property.
SELECT c.bce,
       c.name,
       g.legal_form,
       g.nace_code,
       g.nace_label,
       g.founding_date,
       g.employees,
       g.equity_eur,
       g.payment_score,
       g.status
FROM er.company c
LEFT JOIN biz_vault.sat_company_graydon_current g ON g.company_hk = c.company_hk
ORDER BY c.bce
