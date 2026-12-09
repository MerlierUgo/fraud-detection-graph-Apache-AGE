-- Expert = one claims assessor, resolved from the free text of CLAIMS_SYS to the key
-- NAME|initial (docs/entity_resolution.md, E11). `label` is a readable spelling.
-- er.expert.n_claims is left out: it is a count the graph already answers (G15).
SELECT e.expert_id,
       e.label,
       e.name_key
FROM er.expert e
ORDER BY e.expert_id
