/* =============================================================================
   TUTO CYPHER SUR APACHE AGE — DÉBUTANT, DE ZÉRO
   Graphe : fraud_graph (POC fraud detection)

   Mode d'emploi
   - Exécute UN bloc à la fois (sélection + exécution dans ton éditeur).
   - Chaque étape contient :  EXPLICATION -> EXEMPLES -> TEST (ce que tu dois
     vérifier) -> À TOI (exercices). Les solutions sont à la fin du fichier.
   - Labels et propriétés utilisés : ceux de ton POC
       Nœuds  : Person(first_name, last_name), Claim(claim_number, incident_type,
                amount_claimed), Policy(policy_number, product), Address(label)
       Arêtes : (Person)-[:INVOLVED_IN {role}]->(Claim)
                (Claim)-[:ON_POLICY]->(Policy)
                (Person)-[:HOLDS]->(Policy)
                (Person)-[:LIVES_AT {since, until}]->(Address)
     Si un nom diffère chez toi, l'étape 1 te le montrera : adapte et continue.
   ============================================================================= */


/* =============================================================================
   ÉTAPE 0 — L'ANATOMIE D'UNE REQUÊTE AGE
   -----------------------------------------------------------------------------
   AGE est une extension PostgreSQL : le Cypher s'écrit DANS du SQL.

     SELECT * FROM cypher('nom_du_graphe', $$
         ...ta requête Cypher...
     $$) AS (colonne1 agtype, colonne2 agtype);

   - cypher() est une fonction SQL qui renvoie une TABLE.
   - $$ ... $$ délimite une chaîne sans avoir à échapper les apostrophes.
   - AS (...) est OBLIGATOIRE : une colonne par élément du RETURN, même nombre,
     même ordre. Le type est toujours agtype (le type "JSON-like" d'AGE).
   - Si ta requête n'a pas de RETURN (écriture), mets quand même AS (a agtype).
   ============================================================================= */

-- À lancer au début de chaque session (nouvelle connexion)
LOAD 'age';                                   -- parfois inutile selon l'install : sans erreur, c'est bon
SET search_path = ag_catalog, "$user", public;

-- La requête la plus simple possible : renvoyer une constante
SELECT * FROM cypher('fraud_graph', $$
    RETURN 1 + 1
$$) AS (resultat agtype);

-- TEST : tu dois obtenir une ligne avec 2.
-- Essaie de retirer le "AS (resultat agtype)" : lis l'erreur, tu la reverras souvent.


/* =============================================================================
   ÉTAPE 1 — EXPLORER UN GRAPHE INCONNU
   -----------------------------------------------------------------------------
   Premier réflexe sur n'importe quel graphe (y compris chez Allianz) :
   quels types de nœuds, quels types d'arêtes, quelles propriétés ?

   Particularité AGE : un nœud a UN SEUL label (pas plusieurs comme Neo4j ou
   FalkorDB). label(x) marche pour les nœuds ET les arêtes.
   ============================================================================= */

-- 1a) Nombre de nœuds par label
SELECT * FROM cypher('fraud_graph', $$
    MATCH (n)
    RETURN label(n) AS label, count(*) AS total
    ORDER BY total DESC
$$) AS (label agtype, total agtype);

-- 1b) Nombre d'arêtes par type, avec le label de départ et d'arrivée
SELECT * FROM cypher('fraud_graph', $$
    MATCH (a)-[r]->(b)
    RETURN label(a) AS depuis, label(r) AS relation, label(b) AS vers, count(*) AS total
    ORDER BY total DESC
$$) AS (depuis agtype, relation agtype, vers agtype, total agtype);

-- 1c) Les propriétés d'un nœud de chaque type (remplace Claim par Person, Policy…)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)
    RETURN properties(c)
    LIMIT 3
$$) AS (props agtype);

-- 1d) Juste les noms des propriétés
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)
    RETURN keys(p)
    LIMIT 1
$$) AS (cles agtype);

-- TEST :
--  - 1b te donne le "schéma" du graphe : dessine-le sur papier (boîtes + flèches).
--  - Vérifie que chaque relation va dans le sens attendu (Person -> Claim, etc.).
--
-- À TOI :
--  Ex 1.1  Affiche les propriétés d'une arête LIVES_AT (indice : MATCH ()-[l:LIVES_AT]->()).
--  Ex 1.2  Quels labels existent dans ton graphe en plus des 4 listés en tête de fichier ?


/* =============================================================================
   ÉTAPE 2 — MATCH, WHERE, RETURN : FILTRER DES NŒUDS
   -----------------------------------------------------------------------------
   MATCH  = le motif à chercher       (≈ FROM)
   WHERE  = les conditions            (≈ WHERE)
   RETURN = ce qu'on renvoie          (≈ SELECT)
   ORDER BY / SKIP / LIMIT            (comme en SQL)
   Les chaînes sont entre apostrophes simples : 'VOS'.
   ============================================================================= */

-- 2a) Toutes les personnes nommées VOS
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)
    WHERE p.last_name = 'VOS'
    RETURN p.first_name, p.last_name
$$) AS (first_name agtype, last_name agtype);

-- 2b) Les 10 sinistres les plus chers
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)
    RETURN c.claim_number, c.incident_type, c.amount_claimed
    ORDER BY c.amount_claimed DESC
    LIMIT 10
$$) AS (claim agtype, incident agtype, amount agtype);

-- 2c) Opérateurs de chaînes : STARTS WITH, ENDS WITH, CONTAINS
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)
    WHERE p.last_name STARTS WITH 'VAN'
    RETURN p.last_name, p.first_name
    LIMIT 10
$$) AS (last_name agtype, first_name agtype);

-- 2d) IN, AND, OR, NOT, et une fonction (toUpper)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)
    WHERE c.incident_type IN ['theft', 'fire'] AND c.amount_claimed > 5000
    RETURN c.claim_number, toUpper(c.incident_type), c.amount_claimed
    LIMIT 10
$$) AS (claim agtype, incident agtype, amount agtype);
-- (adapte 'theft' / 'fire' aux valeurs réelles de incident_type : voir Ex 2.1)

-- 2e) DISTINCT
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)
    RETURN DISTINCT c.incident_type
$$) AS (incident agtype);

-- TEST : 2e te donne les vraies valeurs de incident_type. Corrige 2d avec elles.
--
-- À TOI :
--  Ex 2.1  Liste les produits (product) distincts des polices.
--  Ex 2.2  Les 5 sinistres les moins chers dont le type n'est PAS celui le plus fréquent.
--  Ex 2.3  Les personnes dont le nom de famille contient 'MAN' (attention à la casse).


/* =============================================================================
   ÉTAPE 3 — LES RELATIONS : LE CŒUR DU CYPHER
   -----------------------------------------------------------------------------
   (a)-[r:TYPE]->(b)   relation orientée de a vers b
   (a)-[r:TYPE]-(b)    peu importe le sens
   (a)-[:TYPE]->(b)    on ne nomme pas la relation si on n'en a pas besoin
   Les propriétés d'une relation se lisent comme celles d'un nœud : r.role
   ============================================================================= */

-- 3a) Qui est impliqué dans un sinistre donné, et avec quel rôle
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN p.first_name, p.last_name, r.role
$$) AS (first_name agtype, last_name agtype, role agtype);

-- 3b) Les rôles possibles
SELECT * FROM cypher('fraud_graph', $$
    MATCH ()-[r:INVOLVED_IN]->()
    RETURN r.role, count(*) AS total
    ORDER BY total DESC
$$) AS (role agtype, total agtype);

-- 3c) Le sens compte : cette requête doit renvoyer 0 ligne
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:INVOLVED_IN]->(p:Person)
    RETURN count(*)
$$) AS (total agtype);

-- 3d) Sans le sens : on retrouve les lignes
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:INVOLVED_IN]-(p:Person)
    RETURN count(*)
$$) AS (total agtype);

-- TEST : 3c = 0 et 3d = le nombre d'arêtes INVOLVED_IN de l'étape 1b.
--        Si ce n'est pas le cas, ton sens de relation n'est pas celui que tu crois.
--
-- À TOI :
--  Ex 3.1  Tous les sinistres où une personne nommée VOS est "third_party"
--          (adapte au nom réel du rôle tiers vu en 3b).
--  Ex 3.2  Les numéros de police détenues (HOLDS) par une personne de ton choix.


/* =============================================================================
   ÉTAPE 4 — PLUSIEURS SAUTS : SUIVRE UN CHEMIN
   -----------------------------------------------------------------------------
   On enchaîne les motifs. Réutiliser une variable = imposer que c'est LE MÊME nœud.
   Deux motifs séparés par une virgule dans un même MATCH = les deux doivent exister.
   ============================================================================= */

-- 4a) Sinistre -> police <- titulaire
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:ON_POLICY]->(pol:Policy)<-[:HOLDS]-(h:Person)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN c.incident_type, c.amount_claimed, pol.policy_number, pol.product, h.last_name
$$) AS (incident agtype, amount agtype, policy agtype, product agtype, holder agtype);

-- 4b) Où habitent les personnes impliquées dans ce sinistre ? (virgule = 2 motifs liés par p)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim),
          (p)-[l:LIVES_AT]->(a:Address)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN p.last_name, r.role, a.label, l.since, l.until
$$) AS (last_name agtype, role agtype, address agtype, since agtype, until agtype);

-- 4c) Le titulaire de la police est-il lui-même impliqué dans le sinistre ?
--     (h apparaît deux fois : c'est la même personne)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (h:Person)-[:HOLDS]->(pol:Policy)<-[:ON_POLICY]-(c:Claim),
          (h)-[r:INVOLVED_IN]->(c)
    RETURN c.claim_number, h.last_name, r.role
    LIMIT 10
$$) AS (claim agtype, holder agtype, role agtype);

-- TEST : 4c ne doit renvoyer que des cas où le titulaire a un rôle dans SON sinistre
--        (souvent "policyholder"/"insured"). Un rôle "third_party" ici serait bizarre :
--        c'est déjà une piste de fraude (assuré tiers de son propre sinistre) ou un bug de données.
--
-- À TOI :
--  Ex 4.1  Pour un sinistre, affiche son produit d'assurance ET l'adresse actuelle du titulaire.
--  Ex 4.2  Les sinistres dont AUCUNE personne impliquée n'est le titulaire de la police
--          (indice : c'est plus simple après l'étape 6).


/* =============================================================================
   ÉTAPE 5 — AGRÉGER ET FILTRER : WITH (ton premier scénario de fraude)
   -----------------------------------------------------------------------------
   count(), sum(), avg(), min(), max(), collect() (fait une liste).
   Pas de GROUP BY : Cypher groupe automatiquement par les colonnes non agrégées.
   WITH = un RETURN intermédiaire. Il sert à :
     - filtrer sur un agrégat (≈ HAVING en SQL)
     - enchaîner plusieurs étapes de calcul
   ============================================================================= */

-- 5a) Nombre de sinistres par personne (top 10)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[:INVOLVED_IN]->(c:Claim)
    RETURN p.first_name, p.last_name, count(c) AS nb_claims
    ORDER BY nb_claims DESC
    LIMIT 10
$$) AS (first_name agtype, last_name agtype, nb_claims agtype);

-- 5b) SCÉNARIO "adresse partagée" : adresses ACTUELLES de plus de 3 personnes
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address)
    WHERE l.until IS NULL OR l.until = ''
    WITH a, count(DISTINCT p) AS nb_personnes, collect(p.last_name) AS noms
    WHERE nb_personnes > 3
    RETURN a.label, nb_personnes, noms
    ORDER BY nb_personnes DESC
$$) AS (address agtype, nb_personnes agtype, noms agtype);

-- 5c) Même scénario, mais seulement les personnes impliquées dans au moins un sinistre
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address),
          (p)-[:INVOLVED_IN]->(c:Claim)
    WHERE l.until IS NULL OR l.until = ''
    WITH a, count(DISTINCT p) AS nb_personnes, count(DISTINCT c) AS nb_claims
    WHERE nb_personnes > 2
    RETURN a.label, nb_personnes, nb_claims
    ORDER BY nb_claims DESC
    LIMIT 20
$$) AS (address agtype, nb_personnes agtype, nb_claims agtype);

-- TEST : compare 5b et 5c. Pourquoi count(DISTINCT p) et pas count(p) en 5c ?
--        (indice : une personne avec 3 sinistres produit 3 lignes avant le WITH)
--
-- À TOI :
--  Ex 5.1  Montant total et moyen réclamé par type d'incident.
--  Ex 5.2  Les polices avec plus de 2 sinistres, avec la liste de leurs numéros de sinistre.
--  Ex 5.3  Parmi les personnes de 5a, lesquelles ont eu au moins 2 rôles DIFFÉRENTS ?
--          (indice : collect(DISTINCT r.role) puis size())  -> scénario "inversion de rôles"


/* =============================================================================
   ÉTAPE 6 — OPTIONAL MATCH : LE LEFT JOIN DU CYPHER
   -----------------------------------------------------------------------------
   MATCH exige que le motif existe. OPTIONAL MATCH garde la ligne et met null.
   ============================================================================= */

-- 6a) Toutes les polices, avec leur nombre de sinistres (0 compris)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (pol:Policy)
    OPTIONAL MATCH (c:Claim)-[:ON_POLICY]->(pol)
    RETURN pol.policy_number, count(c) AS nb_claims
    ORDER BY nb_claims ASC
    LIMIT 10
$$) AS (policy agtype, nb_claims agtype);

-- 6b) Les personnes jamais impliquées dans un sinistre
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)
    OPTIONAL MATCH (p)-[r:INVOLVED_IN]->(:Claim)
    WITH p, count(r) AS nb
    WHERE nb = 0
    RETURN count(p)
$$) AS (sans_sinistre agtype);

-- TEST : nombre de Person (étape 1a) = (personnes avec sinistre) + 6b.
--        Calcule "personnes avec sinistre" avec MATCH ... RETURN count(DISTINCT p) et vérifie.
--
-- À TOI :
--  Ex 6.1  Reprends Ex 4.2 : sinistres sans aucune implication du titulaire.


/* =============================================================================
   ÉTAPE 7 — CO-OCCURRENCE : QUI APPARAÎT AVEC QUI (scénario "groupes récurrents")
   -----------------------------------------------------------------------------
   Deux personnes reliées au même sinistre. Piège classique : chaque paire sort
   deux fois (A,B) et (B,A). On garde un seul sens avec id(p1) < id(p2).
   ============================================================================= */

-- 7a) Paires de personnes qui partagent au moins 2 sinistres
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p1:Person)-[:INVOLVED_IN]->(c:Claim)<-[:INVOLVED_IN]-(p2:Person)
    WHERE id(p1) < id(p2)
    WITH p1, p2, count(c) AS nb_communs, collect(c.claim_number) AS sinistres
    WHERE nb_communs >= 2
    RETURN p1.last_name, p2.last_name, nb_communs, sinistres
    ORDER BY nb_communs DESC
    LIMIT 20
$$) AS (personne1 agtype, personne2 agtype, nb_communs agtype, sinistres agtype);

-- TEST : retire la ligne "WHERE id(p1) < id(p2)" : le nombre de lignes double
--        et chaque paire apparaît aussi avec elle-même ? Vérifie et explique pourquoi non
--        (indice : Cypher n'utilise pas deux fois la même relation dans un motif).
--
-- À TOI :
--  Ex 7.1  Même requête, mais en affichant aussi les rôles de p1 et p2 dans chaque sinistre.
--  Ex 7.2  Paires où p1 est assuré dans un sinistre et tiers dans l'autre, et inversement
--          pour p2 : c'est le "carrousel" de la session 1.


/* =============================================================================
   ÉTAPE 8 — CHEMINS DE LONGUEUR VARIABLE
   -----------------------------------------------------------------------------
   -[*1..3]-  = de 1 à 3 sauts, n'importe quelle relation
   -[:LIVES_AT|INVOLVED_IN*1..4]-  = seulement ces types
   ATTENTION : le nombre de chemins explose vite. Toujours une borne max,
   toujours un LIMIT au début, et méfie-toi des "hubs" (une grosse adresse
   relie tout le monde). C'est un point de performance connu d'AGE.
   ============================================================================= */

-- 8a) Tout ce qui est à 2 sauts max d'un sinistre
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[*1..2]-(x)
    WHERE c.claim_number = 'CL-2023-000012'
    RETURN DISTINCT label(x), count(DISTINCT x)
$$) AS (label agtype, total agtype);

-- 8b) Les sinistres reliés à ce sinistre via une personne ou une adresse (4 sauts max)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[*2..4]-(autre:Claim)
    WHERE c.claim_number = 'CL-2023-000012' AND autre <> c
    RETURN DISTINCT autre.claim_number
    LIMIT 50
$$) AS (claim agtype);

-- TEST : passe 8b à *2..6 et mesure le temps (\timing dans psql). Puis reviens à 4.
--        Note : pas de shortestPath() dans AGE. Pour les plus courts chemins,
--        la centralité ou les communautés, on exporte vers Python (NetworkX).
--
-- À TOI :
--  Ex 8.1  Pourquoi *2..4 et pas *1..4 en 8b ? (regarde le schéma de l'étape 1b)
--  Ex 8.2  Les personnes à 2 sauts d'une personne de ton choix via une adresse commune.


/* =============================================================================
   ÉTAPE 9 — MÉLANGER CYPHER ET SQL (la vraie force d'AGE)
   -----------------------------------------------------------------------------
   cypher() renvoie une table : on peut la mettre dans un CTE, la joindre,
   la trier avec du SQL, la stocker dans une table.
   Conversions agtype -> SQL :
     - nombre :  col::text::numeric
     - chaîne :  trim(both '"' from col::text)   (agtype garde les guillemets)
   ============================================================================= */

-- 9a) CTE + fonctions SQL classiques
WITH claims AS (
    SELECT * FROM cypher('fraud_graph', $$
        MATCH (c:Claim)
        RETURN c.incident_type, c.amount_claimed
    $$) AS (incident agtype, amount agtype)
)
SELECT trim(both '"' from incident::text)                 AS incident,
       count(*)                                           AS nb,
       round(avg(amount::text::numeric), 2)               AS montant_moyen,
       percentile_cont(0.9) WITHIN GROUP (ORDER BY amount::text::numeric) AS p90
FROM claims
GROUP BY 1
ORDER BY nb DESC;

-- 9b) DISTINCT ON : dernière adresse connue de chaque personne
SELECT DISTINCT ON (person_id) person_id, last_name, address, since
FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address)
    RETURN id(p), p.last_name, a.label, l.since
$$) AS (person_id agtype, last_name agtype, address agtype, since agtype)
ORDER BY person_id, since DESC
LIMIT 20;

-- 9c) Stocker un résultat de scénario dans une vraie table (comme le fera ton job)
DROP TABLE IF EXISTS public.tuto_hits_shared_address;
CREATE TABLE public.tuto_hits_shared_address AS
SELECT trim(both '"' from address::text) AS address,
       nb_personnes::text::int           AS nb_personnes
FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address)
    WHERE l.until IS NULL OR l.until = ''
    WITH a, count(DISTINCT p) AS nb_personnes
    WHERE nb_personnes > 3
    RETURN a.label, nb_personnes
$$) AS (address agtype, nb_personnes agtype);

SELECT * FROM public.tuto_hits_shared_address ORDER BY nb_personnes DESC;

-- TEST : la table doit contenir autant de lignes que 5b.
--
-- À TOI :
--  Ex 9.1  Avec 9a, ajoute le montant max par type et classe par montant moyen.
--  Ex 9.2  Crée une table tuto_role_switch à partir de ta solution de l'Ex 5.3.


/* =============================================================================
   ÉTAPE 10 — ÉCRIRE DANS UN GRAPHE (dans un BAC À SABLE, pas dans fraud_graph)
   -----------------------------------------------------------------------------
   CREATE : crée  |  MERGE : crée si absent (idempotent)  |  SET : modifie
   DELETE : supprime  |  DETACH DELETE : supprime un nœud ET ses relations
   ============================================================================= */

SELECT create_graph('sandbox');

-- 10a) Créer deux personnes et une adresse, puis les relier
SELECT * FROM cypher('sandbox', $$
    CREATE (:Person {first_name: 'Alice', last_name: 'DUPONT'}),
           (:Person {first_name: 'Bob',   last_name: 'MARTIN'}),
           (:Address {label: 'Rue de la Loi 16, 1000 Bruxelles'})
$$) AS (a agtype);

SELECT * FROM cypher('sandbox', $$
    MATCH (p:Person), (a:Address)
    CREATE (p)-[:LIVES_AT {since: '2025-01-01'}]->(a)
$$) AS (a agtype);

-- 10b) MERGE : relance ce bloc 3 fois, il ne doit y avoir qu'UNE Carla
SELECT * FROM cypher('sandbox', $$
    MERGE (p:Person {first_name: 'Carla', last_name: 'PEETERS'})
    RETURN p
$$) AS (p agtype);

SELECT * FROM cypher('sandbox', $$
    MATCH (p:Person {first_name: 'Carla'}) RETURN count(p)
$$) AS (total agtype);

-- 10c) SET : fermer l'intervalle d'adresse de Bob (il déménage)
SELECT * FROM cypher('sandbox', $$
    MATCH (:Person {first_name: 'Bob'})-[l:LIVES_AT]->(:Address)
    SET l.until = '2026-06-30'
    RETURN l
$$) AS (l agtype);

-- 10d) Voir tout le bac à sable
SELECT * FROM cypher('sandbox', $$
    MATCH (n) OPTIONAL MATCH (n)-[r]->(m)
    RETURN n, r, m
$$) AS (n agtype, r agtype, m agtype);

-- 10e) DETACH DELETE
SELECT * FROM cypher('sandbox', $$
    MATCH (p:Person {first_name: 'Alice'}) DETACH DELETE p
$$) AS (a agtype);

-- TEST : remplace CREATE par MERGE en 10a et relance deux fois : que se passe-t-il ?
--        Pourquoi MERGE est indispensable pour un job batch relancé par UC4 ?
--
-- À TOI :
--  Ex 10.1  Ajoute un sinistre à Bob avec le rôle "insured" puis un à Carla où Bob est "third_party".
--
-- Nettoyage final (supprime tout le graphe sandbox)
-- SELECT drop_graph('sandbox', true);


/* =============================================================================
   ÉTAPE 11 — PIÈGES AGE À RETENIR (à recopier dans ta fiche)
   -----------------------------------------------------------------------------
   1. AS (...) obligatoire, autant de colonnes que dans le RETURN.
   2. search_path (et parfois LOAD 'age') à chaque nouvelle connexion.
   3. Un seul label par nœud.
   4. Tout sort en agtype : conversions ::text::numeric et trim des guillemets.
   5. Pas de shortestPath, pas d'algorithmes de graphe intégrés -> Python.
   6. Chemins variables : toujours bornés, attention aux nœuds très connectés.
   7. Une propriété absente renvoie null (pas d'erreur) : une faute de frappe
      dans un nom de propriété donne 0 résultat silencieusement.
   8. Dates en chaînes ISO 'AAAA-MM-JJ' pour que les comparaisons marchent.
   ============================================================================= */


/* =============================================================================
   SOLUTIONS (essaie d'abord !)
   ============================================================================= */

/*
-- Ex 1.1
SELECT * FROM cypher('fraud_graph', $$
    MATCH ()-[l:LIVES_AT]->() RETURN properties(l) LIMIT 3
$$) AS (props agtype);

-- Ex 2.1
SELECT * FROM cypher('fraud_graph', $$
    MATCH (pol:Policy) RETURN DISTINCT pol.product
$$) AS (product agtype);

-- Ex 2.3  (toUpper pour ignorer la casse)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person) WHERE toUpper(p.last_name) CONTAINS 'MAN'
    RETURN p.last_name LIMIT 20
$$) AS (last_name agtype);

-- Ex 3.1
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim)
    WHERE p.last_name = 'VOS' AND r.role = 'third_party'
    RETURN p.first_name, c.claim_number
$$) AS (first_name agtype, claim agtype);

-- Ex 4.1
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:ON_POLICY]->(pol:Policy)<-[:HOLDS]-(h:Person),
          (h)-[l:LIVES_AT]->(a:Address)
    WHERE c.claim_number = 'CL-2023-000012' AND (l.until IS NULL OR l.until = '')
    RETURN pol.product, h.last_name, a.label
$$) AS (product agtype, holder agtype, address agtype);

-- Ex 5.1
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)
    RETURN c.incident_type, sum(c.amount_claimed) AS total, avg(c.amount_claimed) AS moyenne
    ORDER BY total DESC
$$) AS (incident agtype, total agtype, moyenne agtype);

-- Ex 5.2
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:ON_POLICY]->(pol:Policy)
    WITH pol, count(c) AS nb, collect(c.claim_number) AS claims
    WHERE nb > 2
    RETURN pol.policy_number, nb, claims
    ORDER BY nb DESC
$$) AS (policy agtype, nb agtype, claims agtype);

-- Ex 5.3  (inversion de rôles)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[r:INVOLVED_IN]->(:Claim)
    WITH p, collect(DISTINCT r.role) AS roles
    WHERE size(roles) >= 2
    RETURN p.first_name, p.last_name, roles
    LIMIT 20
$$) AS (first_name agtype, last_name agtype, roles agtype);

-- Ex 6.1 / 4.2
SELECT * FROM cypher('fraud_graph', $$
    MATCH (c:Claim)-[:ON_POLICY]->(:Policy)<-[:HOLDS]-(h:Person)
    OPTIONAL MATCH (h)-[r:INVOLVED_IN]->(c)
    WITH c, count(r) AS implique
    WHERE implique = 0
    RETURN c.claim_number
    LIMIT 20
$$) AS (claim agtype);

-- Ex 7.2  (carrousel : A assuré / B tiers dans c1, l'inverse dans c2)
SELECT * FROM cypher('fraud_graph', $$
    MATCH (a:Person)-[ra1:INVOLVED_IN]->(c1:Claim)<-[rb1:INVOLVED_IN]-(b:Person),
          (a)-[ra2:INVOLVED_IN]->(c2:Claim)<-[rb2:INVOLVED_IN]-(b)
    WHERE c1 <> c2
      AND ra1.role = 'insured'     AND rb1.role = 'third_party'
      AND ra2.role = 'third_party' AND rb2.role = 'insured'
    RETURN a.last_name, b.last_name, c1.claim_number, c2.claim_number
    LIMIT 20
$$) AS (a agtype, b agtype, claim1 agtype, claim2 agtype);
-- (adapte 'insured' / 'third_party' aux rôles réels vus en 3b)

-- Ex 8.1
-- Un Claim n'est jamais relié directement à un autre Claim : il faut au moins
-- 2 sauts (Claim - Person - Claim). *1..4 ne change rien au résultat mais
-- fait travailler AGE pour rien sur les chemins d'1 saut.

-- Ex 8.2
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[:LIVES_AT]->(a:Address)<-[:LIVES_AT]-(voisin:Person)
    WHERE p.last_name = 'VOS' AND voisin <> p
    RETURN DISTINCT voisin.first_name, voisin.last_name, a.label
    LIMIT 20
$$) AS (first_name agtype, last_name agtype, address agtype);

-- Test étape 10 : CREATE crée des doublons à chaque exécution, MERGE non.
-- Un job relancé après un échec (code retour 1, relance UC4) doit pouvoir
-- tourner deux fois sans dupliquer le graphe : c'est l'idempotence.
*/
