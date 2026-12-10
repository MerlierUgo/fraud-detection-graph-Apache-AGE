# Apache AGE 1.6.0 (PostgreSQL 16) — notes vérifiées

Tout ce qui suit a été **constaté** sur `apache/age:release_PG16_1.6.0` (PostgreSQL 16.10),
avec le rôle non superuser `pipeline`. Les tests `tests/test_age_capabilities.py` et
`tests/test_smoke_age.py` en sont la preuve exécutable : si l'image change, ils le diront.

## Versions
- Pour PG16, la dernière release AGE publiée est **1.6.0**. Les 1.7.0 / 1.8.0 n'existent que pour
  PG17 / PG18. À aligner avec la version de production du client dès qu'elle est connue.
- Le tag `latest` ne vise pas PG16 : toujours figer le tag.

## Session
- L'image démarre avec `shared_preload_libraries=age`. Un rôle non superuser **ne peut pas**
  exécuter `LOAD 'age'` (« access to library "age" is not allowed ») — et n'en a pas besoin.
- Il suffit de `SET search_path = ag_catalog, "$user", public` → `core.db.prepare_age()`.
- Droits nécessaires au rôle `pipeline` : `CREATE` sur la base (un graphe = un schéma),
  `USAGE` sur `ag_catalog`, `SELECT` sur `ag_catalog.ag_graph` / `ag_label`
  (cf. `sql/init/02_roles.sh`).

## Appeler Cypher
```sql
SELECT * FROM cypher('fraud_graph', $$ MATCH (p:Person {pid: $pid}) RETURN p $$, %s) AS (p agtype);
```
- Le texte Cypher doit être une **constante** dollar-quotée : on l'inline, donc il ne doit
  jamais contenir de valeur. Les valeurs passent par le 3ᵉ argument (map agtype),
  liable comme un paramètre psycopg ordinaire (`%s` ou `%s::agtype` : les deux marchent).
- La liste de colonnes `AS (...)` est obligatoire et doit correspondre au `RETURN`.
- Avec des paramètres, psycopg interprète `%` : `core.db.cypher()` échappe le texte (`%` → `%%`).

## Format de sortie (`agtype`)
Texte JSON annoté : `{...}::vertex`, `{...}::edge`, `[...]::path`, `1.5::numeric`.
`core.agtype.parse_agtype()` retire les annotations hors chaînes et renvoie des objets Python.

## openCypher : supporté / non supporté
| Fonctionnalité | 1.6.0 | Contournement |
|---|---|---|
| `CREATE`, `MATCH`, `OPTIONAL MATCH`, `WHERE EXISTS(pattern)` | ✔ | |
| `MERGE` simple | ✔ | |
| `MERGE … ON CREATE SET / ON MATCH SET` | ✘ | `MERGE` puis `SET` séparé, ou upsert en SQL |
| Chemins à longueur variable `[*1..3]` | ✔ | toujours borner (explosion sur les hubs) |
| `shortestPath` / `allShortestPaths` | ✘ | NetworkX (`graph_utils.export_to_networkx`) |
| `UNWIND $rows` (insertion par lots) | ✔ | brique de base du chargement en masse |
| Compréhension de liste, `collect`, `size` | ✔ | |
| `FOREACH` | ✘ | `UNWIND` |
| `CALL { … }` (sous-requêtes) | ✘ | CTE SQL autour de `cypher()` |
| Multi-label `(:A:B)` | ✘ | un seul label + propriété `kind` |
| Contraintes d'unicité | ✘ | idempotence à notre charge (index unique SQL possible sur la table du label) |
| Algorithmes (GDS, APOC) | ✘ | NetworkX |
| `RETURN x, count(*) AS total ORDER BY total` (tri sur l'alias d'un agrégat) | ✘ « could not find rte for total » (vérifié le 2026-12-10) | `ORDER BY count(*)`, ou agréger dans un `WITH` puis `RETURN … ORDER BY total` |

## Stockage, index, chargement en masse
- Chaque label est une **table PostgreSQL** dans le schéma du graphe (`fraud_graph."Person"`),
  colonnes `id graphid`, `properties agtype` (+ `start_id`, `end_id` pour les arêtes).
- **Aucun index sur les tables de labels.** Seules les tables parentes `_ag_label_vertex` et
  `_ag_label_edge` ont une clé primaire. `"Person"` ou `"KNOWS"` n'ont rien, même pas sur `id`,
  `start_id` ou `end_id` (`test_label_tables_have_no_index_by_default`). Il faut donc créer ces
  index soi-même : voir [graph_model.md](graph_model.md), G6.
- Un index est un index d'expression SQL, par exemple :
  `CREATE INDEX ON fraud_graph."Person" (ag_catalog.agtype_access_operator(properties, '"pid"'::agtype));`
  Un index `UNIQUE` de ce type remplace la contrainte d'unicité absente.
- **La forme du filtre décide de l'index utilisé** (`test_match_map_form_is_containment_where_form_is_equality`) :

  | Écriture Cypher | Traduction SQL par AGE | Index utilisable |
  |---|---|---|
  | `(n:Person {pid: $v})` (forme map) | `properties @> {"pid": …}` (containment) | GIN sur `properties` |
  | `(n:Person) WHERE n.pid = $v` | `agtype_access_operator(properties, '"pid"') = …` | btree d'expression, ou hash join |

### Chargement en masse : mesures (phase 4)
Conditions : 10 000 nœuds `A`, 10 000 nœuds `B`, 50 000 arêtes `A → B` choisies au hasard, lots de
1 000 lignes envoyés via `cypher()` et `UNWIND $rows`, conteneur local (Docker Desktop, Windows).

| Étape | Variante | Durée |
|---|---|---|
| Nœuds | `UNWIND $rows AS r CREATE (n:A {k: r.k, x: r.x})` | 20 000 nœuds en ≈ 1,1 s |
| Arêtes | `MATCH (a:A), (b:B) WHERE a.k = r.a AND b.k = r.b`, sans index | hash join, ≈ 0,25 s par lot |
| Arêtes | même forme, index btree sur `k` + `ANALYZE` | hash join, 50 000 arêtes en ≈ 12,5 s |
| Arêtes | `MATCH (a:A {k: r.a}), (b:B {k: r.b})`, sans index | **nested loop, ≈ 20 s par lot** |
| Arêtes | forme map, index GIN sur `properties` | bitmap index scan, ≈ 13,5 s |

Conclusion :
- on charge les arêtes avec la forme `WHERE` ;
- on crée les index **après** le chargement des nœuds, puis on lance `ANALYZE` ;
- les deux autres options n'ont pas été nécessaires :
  - `load_labels_from_file` / `load_edges_from_file` lisent un CSV **côté serveur**, donc un
    fichier à déposer dans le conteneur ;
  - l'INSERT direct dans les tables de labels dépend des détails internes d'AGE.

Le jeu dev complet se charge, index compris, en ≈ 9 s pour la livraison 1 (23 580 nœuds,
27 193 arêtes) et en ≈ 12 s pour le graphe complet (30 329 nœuds, 50 507 arêtes).

### Lecture : formes de requête et performances (phase 4, graphe complet)
Mesuré sur le graphe dev complet (30 329 nœuds, 50 507 arêtes, 10 labels de nœuds, 20 d'arêtes),
avec les index du chargeur. AGE traduit chaque motif en jointures SQL sur les tables de labels ;
trois formes coûtent très cher :

| Forme | Ce qu'AGE en fait | Effet mesuré |
|---|---|---|
| arête **sans direction** `(a)-[e]-(b)` | condition de jointure `(e.start_id = a.id AND e.end_id = b.id) OR (…inverse…)` : ni index ni hash join | un seul saut depuis le plus gros courtier : **plus de 60 s** (annulé) |
| nœud **sans label** `(b)` | `Append` sur les 10 tables de nœuds | chaque `(b)` anonyme se compare à tous les nœuds |
| chemin variable `MATCH p = (s:L)-[*1..h]-()` | la fonction `age_vle` trouve les chemins vite (≈ 0,1 s), puis le nœud d'arrivée anonyme est rattaché par boucle imbriquée à **tous** les nœuds, avec un filtre de fonction (`age_match_vle_terminal_edge`) | coût ≈ chemins × nœuds : 216 chemins = 6,5 millions de lignes rejetées, 1,5 à 2,4 s ; 3 772 chemins = 17 s |

Ce qui marche (mesures de la phase 4, quand l'expert était un nœud `Expert` relié par
`ASSESSED_BY` ; en v2 il est un `Person` relié par `INVOLVED_IN {role: 'expert'}`, la leçon
reste la même) :
- **un label sur le nœud d'arrivée** d'un chemin variable : `(s:Expert)-[*1..1]-(c:Claim)`
  passe de 2,4 s à 0,09 s ;
- **le chemin écrit en entier**, labels, types et sens compris :
  `(s:Expert)<-[:ASSESSED_BY]-(c:Claim)<-[:INVOLVED_IN]-(x:Person)` : 3 ms, contre 1 s pour
  `(s:Expert)-[*2..2]-(x:Person)` (même résultat, 491 lignes) ;
- pour explorer sans connaître les types (`make viz`), un parcours saut par saut, chaque saut
  en **deux requêtes orientées** `(s)-[e]->(b)` et `(s)<-[e]-(b)` avec `WHERE id(s) IN $ids` :
  1 à 4 s autour des nœuds les plus connectés, contre 2 à 18 s pour le chemin variable. Le
  filtre `id(s) IN $ids` n'est pas indexable (il reconstruit chaque sommet), ce qui coûte
  ≈ 0,5 s par requête : acceptable pour un outil d'exploration.
