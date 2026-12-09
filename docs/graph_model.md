# Graphe de fraude AGE (phase 4)

Ce document décrit le graphe `fraud_graph` et **justifie chaque choix** (décisions G1 à G11).
La phase 4 est livrée en deux fois :
- **livraison 1** (ce document) : le cœur sinistre, c'est-à-dire personnes, sinistres, polices,
  véhicules et logements ;
- **livraison 2** : bâtiments, sociétés et garages, courtiers, experts, demandes CRM, et paires ER
  « à revoir ».

```
make graph      # reconstruit le graphe (≈ 10 s sur le jeu dev)
make pipeline   # vault -> ER -> graphe
uv run pytest tests/graph
```

Code : [graph/](../graph/). SQL : [sql/graph/](../sql/graph/). Tests :
[tests/graph/](../tests/graph/). Limites d'AGE : [age_notes.md](age_notes.md).

---

## 1. À quoi sert le graphe

Le Data Vault range les données **par système**, l'entity resolution (ER) dit **qui est qui**.
Le graphe met les deux ensemble sous la forme qui rend la fraude visible : des **entités
résolues** reliées par des **relations**. Un scénario (phase 5) devient alors une question de
forme dans le graphe, par exemple « qui est relié à quoi, combien de fois, à quelle distance »,
plutôt qu'une jointure SQL à six tables.

```
er.*  (personnes, véhicules, logements résolus)  ─┐
raw_vault.link_*  (qui est lié à quoi)            ├─► sql/graph/*.sql ─► graph/load.py ─► fraud_graph
biz_vault.*_current  (attributs à jour)          ─┘
```

Rappel ([CLAUDE.md](../CLAUDE.md)) : le schéma `truth` n'est jamais lu, et le rôle `pipeline`
n'y a d'ailleurs aucun droit. Un test vérifie aussi qu'aucun fichier de `sql/graph/` ne le cite.

---

## 2. Le modèle (livraison 1)

```
(Person) ──HOLDS──────────────────► (Policy) ──COVERS──────────────────► (Vehicle)
(Person) ──INVOLVED_IN {role}─────► (Claim)  ──ON_POLICY───────────────► (Policy)
                                    (Claim)  ──INVOLVES_VEHICLE {role}─► (Vehicle)
(Person) ──LIVES_AT {since,until}─► (Address) ◄──RISK_AT {since,until}── (Policy)
```

### Nœuds

| Label | Clé | Source | Propriétés |
|---|---|---|---|
| `Person` | `person_id` | `er.person` | `first_name`, `last_name`, `birth_date`, `n_mentions`, `domains` (systèmes qui la connaissent), `rsr_listed`, `rsr_registration_date` |
| `Claim` | `claim_number` | `hub_claim` + `sat_claim_cl_current` + `sat_claim_friss_current` | `incident_type`, `occurrence_date`, `report_date`, `occurrence_postcode`, `amount_claimed`, `amount_paid`, `severity`, `status`, `closing_date`, `friss_score`, `friss_alerts` (liste) |
| `Policy` | `policy_number` | `hub_policy` + `sat_policy_pa_current` | `product`, `start_date`, `end_date`, `status`, `termination_reason`, `annual_premium` |
| `Vehicle` | `vehicle_id` | `er.vehicle` | `vin`, `plates` (liste), `make`, `model`, `n_mentions` |
| `Address` | `address_id` | `er.address` + `er.building` | `label`, `box`, `building_id`, `postcode`, `building_units`, `n_mentions` |

### Arêtes

| Label | De → vers | Source | Propriétés |
|---|---|---|---|
| `INVOLVED_IN` | Person → Claim | `link_claim_party` × `er.person_xref` | `role` : insured, driver, third_party, witness, passenger |
| `ON_POLICY` | Claim → Policy | `link_claim_policy` | |
| `HOLDS` | Person → Policy | `link_policy_holder` × `er.person_xref` | |
| `COVERS` | Policy → Vehicle | `link_policy_vehicle` × `er.vehicle_xref` | |
| `INVOLVES_VEHICLE` | Claim → Vehicle | `link_claim_vehicle` × `er.vehicle_xref` | `role` : insured, third_party |
| `LIVES_AT` | Person → Address | `er.address_mention` agrégé | `since`, `until`, `sources`, `n_mentions` |
| `RISK_AT` | Policy → Address | `er.address_mention` (`sat_policy_pa`) agrégé | `since`, `until` |

### Volumes (jeu dev, seed 42)

| Nœuds | | Arêtes | |
|---|---|---|---|
| Person | 5 721 | INVOLVED_IN | 4 475 |
| Claim | 2 005 | ON_POLICY | 2 005 |
| Policy | 6 605 | HOLDS | 6 450 |
| Vehicle | 4 786 | COVERS | 4 385 |
| Address | 4 463 | INVOLVES_VEHICLE | 2 174 |
| | | LIVES_AT | 5 535 |
| | | RISK_AT | 2 169 |

HOLDS (6 450) est inférieur au nombre de polices (6 605) : les 155 polices dont le preneur est
une **société** n'ont pas encore de preneur dans le graphe. Leur arête `HOLDS` Company → Policy
arrive avec la livraison 2.

---

## 3. Décisions

### G1. Reconstruction complète, dans une seule transaction

Chaque exécution fait, **dans une transaction** : `drop_graph`, puis `create_graph`, puis le
chargement complet.

- **Pourquoi pas un chargement incrémental** : les identifiants ER changent quand deux clusters
  fusionnent (E12). Un graphe mis à jour par morceaux garderait des nœuds orphelins de l'ancien
  identifiant. Comme l'ER (E1), le graphe est **recalculé** à chaque fois.
- **Pourquoi une seule transaction** : personne ne voit un graphe à moitié chargé. Une session
  qui lit avant le début du chargement voit l'ancien graphe ; une session qui arrive pendant le
  chargement attend la fin (voir la limite ci-dessous) et voit le nouveau. Un échec annule tout,
  et l'ancien graphe reste intact (exit 1). Le
  comportement est vérifié par `test_graph_rebuild_in_one_transaction_is_atomic`, qui exécute
  deux fois la même séquence sur une même connexion, car AGE garde un cache des labels par
  session.
- **Limite** : pendant le chargement (≈ 10 s), `drop_graph` verrouille le graphe, donc une
  lecture attend la fin. Pour un batch de nuit, c'est acceptable. Si l'application Streamlit
  (phase 7) en souffre, on chargera un graphe `fraud_graph_next` puis on l'échangera.

### G2. Modèle déclaratif : un fichier SQL par type de nœud ou d'arête

[graph/model.py](../graph/model.py) déclare **quoi** charger, sous forme de `NodeSpec` et
d'`EdgeSpec`. [graph/load.py](../graph/load.py) sait **comment** le charger.

- Chaque requête de [sql/graph/](../sql/graph/) renvoie une ligne par nœud ou par arête, et
  chaque colonne devient une propriété. Ajouter une propriété revient donc à ajouter une
  colonne : le code ne change pas.
- Une arête renvoie d'abord `src` et `dst`, les clés de ses deux extrémités.
- Un même label d'arête peut avoir **plusieurs spécifications**, une par couple de labels. Par
  exemple, `HOLDS` part de Person en livraison 1, et aussi de Company en livraison 2.
- Le texte Cypher est fabriqué à partir de ce modèle **statique**. Labels, clés et noms de
  colonnes sont validés par `core.db.check_identifier`. **Toutes les valeurs** passent par le
  paramètre `$rows` ; aucune n'est interpolée dans le texte (règle CLAUDE.md).

### G3. Les nœuds sont des entités résolues, jamais des mentions

On a un nœud `Person` par cluster ER, et non un nœud par fiche source (12 627 fiches donnent
5 721 personnes).

- Un graphe de mentions verrait *trois* personnes là où un fraudeur se présente sous trois
  orthographes : c'est exactement ce que l'ER corrige.
- Pour remonter aux fiches sources, on passe par `er.person_xref` (`party_hk` → `person_id`).
- Plusieurs fiches d'une même personne dans un même sinistre (fautes de frappe dans CLAIMS_SYS)
  donnent **une seule** arête : les requêtes font un `SELECT DISTINCT` sur les identifiants
  résolus.

### G4. Les clés

| Label | Clé | Stable d'un run à l'autre ? |
|---|---|---|
| Claim, Policy | numéro métier (`claim_number`, `policy_number`) | oui |
| Person, Vehicle, Address | identifiant ER (md5 du plus petit membre) | non : il change si deux clusters fusionnent (E12) |

Une clé instable n'est pas un problème, car le graphe est reconstruit à chaque fois (G1). Il
faut seulement ne jamais **conserver** un `person_id` hors du pipeline. Le scoring (phase 5)
devra stocker ses résultats à côté de clés stables, ou être recalculé à chaque run.

Aucun nœud n'est créé pour une clé absente (pas de clé zéro, D5) : pas de super-nœud.

### G5. Dates : celles des extraits mensuels, au format texte ISO

- Le vault reçoit un extrait **par fin de mois** (36 extraits, de 2023-01-31 à 2025-12-31). Un
  déménagement est donc daté **au mois près**. C'est grossier, mais c'est un vrai signal
  temporel.
- `LIVES_AT.since` est le premier extrait qui montre cette adresse pour l'une des fiches de la
  personne. Le premier extrait contient le **stock** : `since = 2023-01-31` veut dire « déjà là
  au début de l'historique », pas « arrivé ce jour-là ».
- `LIVES_AT.until` vaut NULL tant qu'au moins une source donne encore cette adresse comme la
  plus récente. Sinon, c'est la date de l'extrait qui l'a remplacée.
- **Piège** : une fiche CLAIMS_SYS est une photo prise au moment du sinistre et n'est jamais mise
  à jour. Elle peut garder `until = NULL` alors que la personne a déménagé depuis. La propriété
  `sources` dit d'où vient l'information.
- **agtype n'a pas de type date** : les dates sont des chaînes `AAAA-MM-JJ`. L'ordre
  alphabétique est l'ordre chronologique, donc `c.occurrence_date >= '2025-01-01'` fonctionne.
  La fonction `date()` n'existe pas dans AGE 1.6 (vérifié), et `duration.between()` non plus.
  Un écart **en jours** se calcule donc hors du Cypher, en SQL autour de `cypher()` ou en
  Python.
- Les montants (`numeric` en SQL) deviennent des nombres à virgule.

### G6. Index : AGE n'en crée aucun sur les labels

Constat ([age_notes.md](age_notes.md), `test_label_tables_have_no_index_by_default`) : une
table de label comme `"Person"` ou `"INVOLVED_IN"` n'a **aucun index**, même pas sur `id`.
Sans index, chaque parcours d'arête est un parcours séquentiel. Le chargeur crée donc :

| Table | Index | Rôle |
|---|---|---|
| chaque nœud | unique sur `id` | jointure arête → nœud |
| chaque nœud | **unique** sur la clé (`agtype_access_operator(properties, '"person_id"')`) | la contrainte d'unicité qu'AGE n'a pas : un doublon fait échouer le chargement |
| chaque nœud | GIN sur `properties` | requêtes écrites `(p:Person {person_id: $id})` |
| chaque arête | unique sur `id`, et un index sur `start_id` et un sur `end_id` | parcours dans les deux sens |

Un `ANALYZE` suit chaque création d'index, sans quoi le planificateur ignore ces index.

### G7. Méthode de chargement : `UNWIND` par lots, et `WHERE` plutôt que la forme map

Mesuré sur 10 000 + 10 000 nœuds et 50 000 arêtes (voir [age_notes.md](age_notes.md)) :

| Forme du MATCH des extrémités | Plan | 50 000 arêtes |
|---|---|---|
| `MATCH (a:A), (b:B) WHERE a.k = r.a AND b.k = r.b` | hash join | **≈ 12 s**, avec ou sans index |
| `MATCH (a:A {k: r.a}), (b:B {k: r.b})`, sans index GIN | nested loop | ≈ 20 s **par lot de 1 000** (≈ 80 fois plus lent) |
| idem, avec index GIN | bitmap index scan | ≈ 13 s |

Le chargeur utilise la forme `WHERE` (test `test_templates_carry_no_value_and_match_with_where`).
Les nœuds sont créés par `UNWIND $rows AS r CREATE (n:Label {…})`, par lots de 2 000.
L'insertion SQL directe dans les tables d'AGE n'a pas été retenue : elle serait plus rapide,
mais elle dépend des détails internes d'AGE, et le gain ne compte pas à ce volume.

### G8. Le rôle est une propriété de l'arête, pas son label

On écrit `INVOLVED_IN {role: 'witness'}` et non `WITNESS_IN`.

- C'est le même choix que dans le Data Vault, où `role` est une clé enfant dépendante de
  `link_claim_party`.
- « Toutes les personnes liées à ce sinistre, quel que soit leur rôle » reste une requête
  simple. On filtre par `WHERE r.role = 'witness'` quand le rôle compte.
- Une même personne peut avoir deux rôles dans un même sinistre (preneur et conducteur) : ce
  sont alors **deux arêtes**.

### G9. Un garage est une société (livraison 2)

Choix validé avec toi : un garage est un nœud `Company`, relié au sinistre par
`(Claim)-[:REPAIRED_BY]->(Company)`. Il n'y a pas de label `Garage`.

- AGE n'accepte qu'un seul label par nœud.
- Avec deux nœuds pour un même numéro BCE, les dirigeants du garage (motif DIRECTOR_OVERLAP) ne
  seraient pas reliés à ses réparations.

### G10. Listes et valeurs absentes

- `domains`, `plates`, `friss_alerts` et `sources` sont de vraies listes agtype : on écrit
  `'RSR' IN p.domains`.
- Une valeur NULL en SQL donne une propriété **absente** : AGE ne stocke pas la clé (vérifié,
  par exemple `closing_date` d'un sinistre ouvert). En Cypher, une propriété absente vaut
  `null` : on teste avec `IS NULL` / `IS NOT NULL`.

### G11. Ce qui n'est pas (encore) dans le graphe

| Absent | Pourquoi | Quand |
|---|---|---|
| Building, Company (dont les garages), Broker, Expert, Application | volume de relecture | livraison 2 |
| `LIVES_AT` / `RISK_AT` vers un bâtiment quand le logement est inconnu (boîte oubliée) | ces mentions n'ont qu'un `building_id` | livraison 2 |
| Paires de personnes « à revoir » de l'ER (`POSSIBLY_SAME`) | | livraison 2 |
| Téléphone, email | aucun motif injecté ne repose dessus ; ce serait du bruit à ce stade | à rediscuter |
| IBAN | n'existe dans aucune source simulée | — |
| Véhicule propre d'une partie au sinistre (`sat_party_cl.plate`) | colonne libre, aucun lien dans le vault | — |

---

## 4. Interroger le graphe

Depuis Python, on passe toujours par `core.db.cypher()` et des paramètres `$nom` :

```python
from core.db import age_session, cypher

with age_session() as conn:
    rows = cypher(
        conn,
        "MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim {claim_number: $claim}) "
        "RETURN p.last_name, r.role",
        {"claim": "CL-2023-000012"},
        columns=("last_name", "role"),
    )
```

Depuis `make psql` (rôle admin) :

```sql
SET search_path = ag_catalog, "$user", public;
SELECT * FROM cypher('fraud_graph', $$
    MATCH (p:Person)-[l:LIVES_AT]->(a:Address)
    WHERE p.last_name = 'VOS'
    RETURN p.first_name, a.label, l.since, l.until
    ORDER BY l.since
$$) AS (first_name agtype, address agtype, since agtype, until agtype);
```

Pièges AGE utiles pour la phase 5 :
- borner les chemins de longueur variable (`[*1..3]`, jamais `[*]`), sinon la requête explose
  sur les nœuds très connectés ;
- `shortestPath`, `FOREACH`, `CALL {}` et `MERGE … ON CREATE SET` n'existent pas (voir
  [age_notes.md](age_notes.md)) ;
- vérifier avec `EXPLAIN` qu'une requête lente utilise bien les index de G6.
