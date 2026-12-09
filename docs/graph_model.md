# Graphe de fraude AGE (phase 4)

Ce document décrit le graphe `fraud_graph` et **justifie chaque choix** (décisions G1 à G17).
La phase 4 a été livrée en deux fois :
- **livraison 1** (G1 à G11) : le cœur sinistre, c'est-à-dire personnes, sinistres, polices,
  véhicules et logements ;
- **livraison 2** (G12 à G17) : bâtiments, sociétés et garages, courtiers, experts, demandes
  CRM, et paires ER « à revoir ».

```
make graph      # reconstruit le graphe (≈ 12 s sur le jeu dev)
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

## 2. Le modèle

Le cœur sinistre (livraison 1) :

```
(Person) ──HOLDS──────────────────► (Policy) ──COVERS──────────────────► (Vehicle)
(Person) ──INVOLVED_IN {role}─────► (Claim)  ──ON_POLICY───────────────► (Policy)
                                    (Claim)  ──INVOLVES_VEHICLE {role}─► (Vehicle)
(Person) ──LIVES_AT {since,until}─► (Address) ◄──RISK_AT {since,until}── (Policy)
```

Autour (livraison 2) :

```
(Address) ──IN_BUILDING──► (Building) ◄──LIVES_AT / RISK_AT── (Person / Policy)   boîte inconnue
(Company) ──HOLDS────────► (Policy)                                               société preneuse
(Claim)   ──REPAIRED_BY {method}──► (Company)      (Claim) ──ASSESSED_BY──► (Expert)
(Policy)  ──SOLD_BY──► (Broker) ──BROKER_COMPANY──► (Company) ──REGISTERED_AT──► (Address)
(Person)  ──DIRECTOR_OF {role, start_date}──► (Company)
(Person / Company) ──OWNS {pct}──► (Company)
(Person)  ──APPLIED──► (Application) ──FOR_VEHICLE──► (Vehicle)
                       (Application) ──VIA_BROKER───► (Broker)
                       (Application) ──BECAME───────► (Policy)                    demande acceptée
(Person)  ──POSSIBLY_SAME {score, n_pairs, reasons}── (Person)                    doute de l'ER
```

### Nœuds

| Label | Clé | Source | Propriétés |
|---|---|---|---|
| `Person` | `person_id` | `er.person` | `first_name`, `last_name`, `birth_date`, `n_mentions`, `domains` (systèmes qui la connaissent), `rsr_listed`, `rsr_registration_date` |
| `Claim` | `claim_number` | `hub_claim` + `sat_claim_cl_current` + `sat_claim_friss_current` | `incident_type`, `occurrence_date`, `report_date`, `occurrence_postcode`, `amount_claimed`, `amount_paid`, `severity`, `status`, `closing_date`, `friss_score`, `friss_alerts` (liste) |
| `Policy` | `policy_number` | `hub_policy` + `sat_policy_pa_current` | `product`, `start_date`, `end_date`, `status`, `termination_reason`, `annual_premium` |
| `Vehicle` | `vehicle_id` | `er.vehicle` | `vin`, `plates` (liste), `make`, `model`, `n_mentions` |
| `Address` | `address_id` | `er.address` + `er.building` | `label`, `box`, `building_id`, `postcode`, `building_units`, `n_mentions` |
| `Building` | `building_id` | `er.building` | `label` (le plus fréquent de ses logements), `postcode`, `house_number`, `n_units` (boîtes distinctes vues ; 0 = maison sans boîte), `n_mentions` |
| `Company` | `bce` | `er.company` + `sat_company_graydon_current` | `name`, `legal_form`, `nace_code`, `nace_label`, `founding_date`, `employees`, `equity_eur`, `payment_score`, `status` |
| `Broker` | `broker_code` | `hub_broker` + `sat_broker_pa_current` | `broker_name`, `fsma_number` |
| `Expert` | `expert_id` | `er.expert` | `label` (une orthographe lisible), `name_key` (`NOM\|initiale`) |
| `Application` | `application_id` | `hub_application` + `sat_application_crm_current` | `application_date`, `product`, `declared_claims_5y`, `status`, `decision_date`, `decision_reason` |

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
| `IN_BUILDING` | Address → Building | `er.address` | |
| `LIVES_AT` | Person → Building | mentions sans boîte connue (G12) | comme vers Address |
| `RISK_AT` | Policy → Building | idem | `since`, `until` |
| `HOLDS` | Company → Policy | `link_policy_holder` × `link_party_company` | |
| `REPAIRED_BY` | Claim → Company | `er.claim_garage` (G9) | `method` : `bce` (saisie) ou `name` (nom unique chez Graydon) |
| `REGISTERED_AT` | Company → Address | `er.address_mention` (`sat_company_graydon`) agrégé | `since`, `until` |
| `DIRECTOR_OF` | Person → Company | `link_company_director` × `er.person_xref` (G16) | `role`, `start_date` |
| `OWNS` | Person → Company, Company → Company | `link_company_owner_*` (G16) | `pct` |
| `ASSESSED_BY` | Claim → Expert | `er.claim_expert` | |
| `SOLD_BY` | Policy → Broker | `link_policy_broker` | |
| `BROKER_COMPANY` | Broker → Company | `link_broker_company` (G13) | |
| `APPLIED` | Person → Application | `link_application_party` × `er.person_xref` (G17) | |
| `FOR_VEHICLE` | Application → Vehicle | `link_application_vehicle` × `er.vehicle_xref` | |
| `VIA_BROKER` | Application → Broker | `link_application_broker` | |
| `BECAME` | Application → Policy | `link_application_policy` (demandes acceptées) | |
| `POSSIBLY_SAME` | Person → Person | `er.person_match` en `review` (G14) | `score` (max), `n_pairs`, `reasons` |

### Volumes (jeu dev, seed 42)

30 329 nœuds et 50 507 arêtes, chargés en ≈ 12 s.

| Nœuds | | Arêtes | |
|---|---|---|---|
| Person | 5 721 | INVOLVED_IN | 4 475 |
| Claim | 2 005 | ON_POLICY | 2 005 |
| Policy | 6 605 | HOLDS | 6 605 (6 450 personnes + 155 sociétés) |
| Vehicle | 4 786 | COVERS | 4 385 |
| Address | 4 463 | INVOLVES_VEHICLE | 2 174 |
| Building | 3 726 | LIVES_AT | 5 891 (5 535 → Address + 356 → Building) |
| Company | 170 | RISK_AT | 2 220 (2 169 → Address + 51 → Building) |
| Broker | 43 | IN_BUILDING | 4 463 |
| Expert | 6 | REPAIRED_BY | 1 206 (1 016 par BCE + 190 par nom) |
| Application | 2 804 | REGISTERED_AT | 170 |
| | | DIRECTOR_OF | 240 |
| | | OWNS | 215 (197 personnes + 18 sociétés) |
| | | ASSESSED_BY | 961 |
| | | SOLD_BY | 5 576 |
| | | BROKER_COMPANY | 43 |
| | | APPLIED | 2 804 |
| | | FOR_VEHICLE | 1 706 |
| | | VIA_BROKER | 2 370 |
| | | BECAME | 2 646 |
| | | POSSIBLY_SAME | 352 |

Chaque police a exactement un preneur, personne ou société ; chaque logement est dans
exactement un bâtiment (testé).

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
  exemple, `HOLDS` part de Person ou de Company, `LIVES_AT` arrive sur Address ou Building.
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
| Claim, Policy, Application | numéro métier (`claim_number`, `policy_number`, `application_id`) | oui |
| Company, Broker | numéro BCE normalisé, code courtier | oui |
| Building, Expert | md5 d'une clé déterministe (code postal + rue + numéro ; `NOM\|initiale`) | oui, tant que la standardisation ne change pas |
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

### G9. Un garage est une société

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

### G11. Ce qui n'est pas dans le graphe

| Absent | Pourquoi |
|---|---|
| Téléphone, email | aucun motif injecté ne repose dessus ; ce serait du bruit à ce stade (à rediscuter) |
| IBAN | n'existe dans aucune source simulée |
| Véhicule propre d'une partie au sinistre (`sat_party_cl.plate`) | colonne libre, aucun lien dans le vault |
| Adresse du courtier dans POLICY_ADMIN (`sat_broker_pa`) | redondante : la société du courtier a son siège (`REGISTERED_AT`, Graydon) |
| `REGISTERED_AT` vers un bâtiment | aucune adresse Graydon sans logement connu dans les données ; à ajouter si le cas apparaît |
| Compteurs d'activité (`er.expert.n_claims`) | le graphe y répond lui-même (G15) |

### G12. Deux niveaux d'adresse : le logement et le bâtiment

L'ER résout une adresse à deux niveaux (E4) : le **bâtiment** (code postal + rue + numéro) et
le **logement** (bâtiment + boîte). Le graphe garde les deux.

- `(Address)-[:IN_BUILDING]->(Building)` : chaque logement appartient à un bâtiment.
- Quand la boîte manque dans un immeuble à plusieurs logements, l'ER ne sait pas **quel**
  logement : la mention n'a qu'un `building_id`. Elle devient `LIVES_AT` (ou `RISK_AT`) **vers
  le bâtiment**, avec les mêmes propriétés que vers un logement. On ne devine pas le logement.
- Une même personne peut avoir les deux arêtes : une source donne la boîte, une autre l'oublie.
- Pourquoi c'est utile : « 8 personnes à la même adresse » ne dit pas la même chose selon que
  c'est le même logement ou 8 logements d'un immeuble. Le graphe permet de poser la question au
  bon niveau, en passant ou non par `IN_BUILDING`. Comment s'en servir pour séparer le suspect du
  bénin, c'est la phase 5.
- `LIVES_AT` arrive donc sur deux labels. Pour un logement précis, on écrit `(:Address)` ; pour
  tout ce qui touche un bâtiment, on combine les deux chemins.

### G13. Un courtier est un nœud à part, relié à sa société

`(Broker)-[:BROKER_COMPANY]->(Company)`, alors qu'un garage **est** une `Company` (G9).

- La différence : un courtier a **sa propre clé métier** dans le vault (`hub_broker`, code
  courtier de POLICY_ADMIN) et ses propres attributs (n° FSMA). Un garage n'a que du texte libre
  dans CLAIMS_SYS (D4) : rien qui mérite un nœud à lui.
- Les dirigeants et actionnaires de la société du courtier restent atteignables, avec un saut de
  plus : `(:Broker)-[:BROKER_COMPANY]->(:Company)<-[:DIRECTOR_OF]-(:Person)`.
- Choix validé avec toi (2026-12-09) : le courtier reste un nœud à part.

### G14. `POSSIBLY_SAME` : les hésitations de l'ER deviennent des arêtes

L'ER compare des **fiches** et rend `match`, `review` ou `non_match` (E8). Une paire `review`
n'est pas fusionnée : les deux fiches peuvent se retrouver dans deux personnes distinctes.
L'arête garde ce doute visible au lieu de le perdre.

- Les paires dont les deux fiches ont fini dans la **même** personne (fusionnées par d'autres
  correspondances) sont écartées : pas de boucle.
- La relation est symétrique : **une seule arête par paire**, de la plus petite `person_id` à la
  plus grande. On l'interroge sans direction : `(a:Person)-[:POSSIBLY_SAME]-(b:Person)`.
- Plusieurs paires de fiches peuvent relier les deux mêmes personnes : `score` = le plus haut,
  `n_pairs` = combien, `reasons` = tous les codes de raison rencontrés (`NAME_ONLY`,
  `SAME_BUILDING`…).
- Volume : 1 031 paires `review` de fiches donnent 352 paires de personnes.

### G15. Pas de compteurs calculés d'avance dans les nœuds

`er.expert.n_claims` (nombre de sinistres de l'expert) n'est **pas** copié sur le nœud
`Expert` : le graphe y répond par une requête, et compter, comparer, trouver ce qui sort de
l'ordinaire, c'est le travail des scénarios (phase 5). Un compteur figé dans le nœud serait en
plus une deuxième vérité à garder cohérente.

Restent des métadonnées de **résolution** (`n_mentions`, `domains`, `n_units`), qui disent
comment l'ER a construit le nœud et ne se retrouvent pas par une requête sur le graphe.
`Address.building_id`, `postcode` et `building_units` (livraison 1) sont désormais redondants
avec le nœud `Building` : on pourra les retirer si tu le souhaites.

### G16. Sociétés : dirigeants et actionnaires (Graydon)

- `(Person)-[:DIRECTOR_OF {role, start_date}]->(Company)` : une arête par (personne, société,
  rôle) ; si deux fiches de dirigeant donnent la même personne, on garde la date de début la plus
  ancienne. Les rôles sont ceux de Graydon (`gérant`, `administrateur`, `administrateur délégué`).
- `(Person)-[:OWNS {pct}]->(Company)` et `(Company)-[:OWNS {pct}]->(Company)` : **du
  propriétaire vers la société détenue**. Dans le vault, `link_company_owner_company` nomme
  `owner_company_hk` l'actionnaire et `company_hk` la société détenue (vérifié dans le DDL).
  Une arête par paire, avec le **plus grand** pourcentage vu (pas la somme : deux fiches d'un
  même actionnaire ne doublent pas sa part).
- Les dirigeants et actionnaires personnes sont des `Person` résolues comme les autres
  (100 % trouvés dans `er.person_xref`) : la même personne peut être dirigeant, conducteur et
  témoin, et c'est le même nœud.

### G17. Les demandes CRM

- `(Person)-[:APPLIED]->(Application)` : le demandeur, résolu par l'ER. Une demande faite sous
  une identité **altérée** peut aboutir à une autre `Person` que la personne d'origine ; quand
  les règles ont hésité, les deux sont reliées par `POSSIBLY_SAME` (G14).
- `(Application)-[:BECAME]->(Policy)` pour une demande acceptée ; une demande refusée reste sans
  police.
- `declared_claims_5y` est **ce que le demandeur a déclaré**, pas ce que le graphe sait : la
  comparaison des deux est un scénario (phase 5).
- `FOR_VEHICLE` et `VIA_BROKER` relient la demande au véhicule et au courtier.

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
- **orienter les arêtes et nommer les labels** dès que le graphe est gros. Mesuré sur le graphe
  complet (détail dans [age_notes.md](age_notes.md)) :
  - `(a)-[e]-(b)` sans direction : AGE joint avec un `OR`, aucun index ne sert, et une requête à
    un seul saut peut dépasser la minute. `(a)-[e]->(b)` est une égalité : jointure par hachage ;
  - un nœud sans label, `(b)`, se compare aux 30 000 nœuds de tous les labels ; `(b:Claim)` ne
    regarde qu'une table ;
  - dans `MATCH p = (s)-[*1..3]-()`, le parcours lui-même est rapide, mais AGE rattache le nœud
    d'arrivée anonyme à **tous** les nœuds du graphe, chemin par chemin : le coût vaut à peu près
    chemins × nœuds. Depuis l'expert le plus chargé :

    | Requête | Résultat | Temps |
    |---|---|---|
    | `(s:Expert)-[*1..1]-()` | 216 chemins | 2,4 s |
    | `(s:Expert)-[*1..1]-(c:Claim)` | 216 | 0,09 s |
    | `(s:Expert)-[*2..2]-(x:Person)` | 491 | 1,0 s |
    | `(s:Expert)<-[:ASSESSED_BY]-(c:Claim)<-[:INVOLVED_IN]-(x:Person)` | 491 | **0,003 s** |

    Quand on sait quel chemin on cherche, **l'écrire en entier** (labels, types d'arêtes, sens)
    est de loin le plus rapide ; le chemin variable sert à explorer ;
- vérifier avec `EXPLAIN` qu'une requête lente utilise bien les index de G6.

## 5. Visualiser un voisinage (`make viz`)

Outil d'exploration, pas un job du pipeline : il dessine **un** nœud et tout ce qui l'entoure
à 1, 2 ou 3 sauts, quel que soit le sens des arêtes, dans une page HTML autonome (pyvis,
vis-network embarqué : aucun accès réseau, s'ouvre hors ligne).

```bash
make viz ARGS="--claim CL-2023-000012"               # 2 sauts par défaut
make viz ARGS="--claim CL-2023-000012 --hops 3 --open"
make viz ARGS="--person <person_id> --hops 2"        # une option par label : --person, --claim,
make viz ARGS="--company 0217095995"                 # --policy, --vehicle, --address, --building,
                                                     # --company, --broker, --expert, --application
```

La page est écrite dans `reports/viz/` (non versionné). Survol d'un nœud ou d'une arête : ses
propriétés, la clé en premier. Sous le graphe, une table dépliable liste chaque nœud affiché
(label, clé, libellé) : c'est là qu'on copie une clé (un clic la sélectionne) pour recentrer la
vue sur ce nœud, utile pour les `person_id` qui sont des hash ; l'info-bulle, elle, disparaît dès
que la souris quitte le nœud. Bordure épaisse : nœud de départ. Couleur **et** forme par label :
10 labels pour 8 couleurs, une couleur n'est partagée qu'à l'intérieur d'une famille
(logement / bâtiment, police / demande) et la forme les distingue toujours. La légende dessine
la forme et donne les comptes.

Comment c'est fait (`graph/viz.py`) :
- un parcours **saut par saut** : chaque saut suit toutes les arêtes des nœuds atteints au saut
  précédent, par deux requêtes **orientées**, `(s)-[e]->(b)` puis `(s)<-[e]-(b)`, avec
  `WHERE id(s) IN $ids`. Le résultat est exactement celui d'un motif `[*1..h]` sans direction
  (testé), mais en 1 à 4 s autour des nœuds les plus connectés (plus gros courtier : 2 497 nœuds
  à 2 sauts), contre 2 à 18 s pour `MATCH p = (s:Label)-[*1..h]-()` sur le graphe complet. Les
  raisons sont les pièges de la section 4 ;
- le label et la clé de départ viennent de `graph/model.py`, `h` est un entier contrôlé (1 à 3)
  : seules des constantes sont écrites dans le texte Cypher, les valeurs passent en paramètres
  `$id` et `$ids` ;
- un saut est dessiné **en entier ou pas du tout** : s'il porterait la vue au-delà de 3 000
  nœuds, il est omis **et la page le dit** (par exemple le 3e saut autour du plus gros courtier).
  Le premier saut est toujours dessiné.

Limite connue : une arête entre deux nœuds tous deux à exactement `h` sauts du départ n'est pas
dessinée (elle n'est sur aucun chemin de longueur ≤ `h` partant du départ). Un saut de plus la
fait apparaître. Autour d'un expert ou d'un gros garage, 2 sauts donnent déjà des centaines de
nœuds : partir d'un nœud moins connecté donne une vue plus lisible.

L'outil montre ce qu'on lui demande ; il ne cherche pas de motif de fraude (phase 5). C'est
une base pour la page Streamlit de la phase 7.
