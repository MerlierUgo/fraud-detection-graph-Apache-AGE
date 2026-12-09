-- 1) À lancer une fois par session : rend cypher() et le type agtype visibles
SET search_path = ag_catalog, "$user", public;

-- 2) Nombre de nœuds par label
SELECT * FROM cypher('fraud_graph', $$
    MATCH (n)
    RETURN label(n) AS label, count(*) AS total
$$) AS (label agtype, total agtype);

-- 3) Les personnes impliquées dans un sinistre, avec leur rôle
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN p.first_name, p.last_name, r.role
$$) AS (first_name agtype, last_name agtype, role agtype);

-- 4) Un chemin à 2 sauts : sinistre -> police <- titulaire
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:ON_POLICY]->(pol:Policy)<-[:HOLDS]-(h:Person)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN c.incident_type, c.amount_claimed, pol.policy_number, pol.product, h.last_name
$$) AS (incident agtype, amount agtype, policy agtype, product agtype, holder agtype);

-- 5) Historique d'adresses (dates des extraits mensuels, until vide = toujours valable)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address)
    WHERE p.last_name = 'VOS'
    RETURN p.first_name, a.label, l.since, l.until
    ORDER BY l.since
    LIMIT 10
$$) AS (first_name agtype, address agtype, since agtype, until agtype);


SELECT DISTINCT ON (s.hk_claim) h.claim_number, s.status, s.amount
FROM hub_claim h
JOIN sat_claim_details s ON s.hk_claim = h.hk_claim
ORDER BY s.hk_claim, s.load_dts DESC;
