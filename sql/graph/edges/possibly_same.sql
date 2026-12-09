-- (Person)-[:POSSIBLY_SAME {score, n_pairs, reasons}]->(Person) (G14)
--
-- er.person_match pairs MENTIONS; a 'review' decision means the rules hesitated, so the two
-- mentions were NOT merged and may sit in two different persons. Mapped to persons:
--   * pairs whose two mentions ended in the same person (merged through other matches) are
--     dropped: no self-loop;
--   * the relation is symmetric, so it is stored once per unordered pair, from the smaller
--     person_id to the larger. Query it without direction: (a)-[:POSSIBLY_SAME]-(b);
--   * several mention pairs can link the same two persons: score = the highest, n_pairs =
--     how many, reasons = every reason code seen (sorted, distinct).
WITH pairs AS (
    SELECT LEAST(x1.person_id, x2.person_id)    AS src,
           GREATEST(x1.person_id, x2.person_id) AS dst,
           m.score,
           m.reasons
    FROM er.person_match m
    JOIN er.person_xref x1 ON x1.party_hk = m.party_hk_1
    JOIN er.person_xref x2 ON x2.party_hk = m.party_hk_2
    WHERE m.decision = 'review'
      AND x1.person_id <> x2.person_id
)
SELECT p.src,
       p.dst,
       max(p.score)  AS score,
       count(*)      AS n_pairs,
       (SELECT array_agg(DISTINCT r ORDER BY r)
        FROM pairs q, unnest(q.reasons) AS r
        WHERE q.src = p.src AND q.dst = p.dst) AS reasons
FROM pairs p
GROUP BY p.src, p.dst
ORDER BY p.src, p.dst
