# Graphe de fraude AGE (phase 4)

Ce document décrit le graphe `fraud_graph` et **justifie chaque choix** (décisions G1 à G18).
La phase 4 a été livrée en deux fois :
- **livraison 1** (G1 à G11) : le cœur sinistre, c'est-à-dire personnes, sinistres, polices,
  véhicules et logements ;
- **livraison 2** (G12 à G17) : bâtiments, sociétés et garages, courtiers, experts, demandes
  CRM, et paires ER « à revoir ».

Puis la **v2** (IARD entreprises, 19 scénarios, `PROMPT_POC_v2_scenarios.md`) l'étend par lots.
Le lot 0 a adopté le **vocabulaire de la spec** (G18) : `LegalParty`, `SUBSIDIARY_OF`,
`PLACED`, `RESULTED_IN`, `CONCERNS_VEHICLE`, rôles `claimant`, `expert`, `repairer`.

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

```mermaid
flowchart LR
    Person -- "INVOLVED_IN {role}" --> Claim
    LegalParty -- "INVOLVED_IN {role: repairer, method}" --> Claim
    Claim -- ON_POLICY --> Policy
    Person -- HOLDS --> Policy
    LegalParty -- HOLDS --> Policy
    Policy -- COVERS --> Vehicle
    Claim -- "CONCERNS_VEHICLE {role}" --> Vehicle
    Person -- "LIVES_AT {since, until}" --> Address
    Person -- "LIVES_AT (boîte inconnue)" --> Building
    Policy -- "RISK_AT {since, until}" --> Address
    Policy -- "RISK_AT (boîte inconnue)" --> Building
    Address -- IN_BUILDING --> Building
    LegalParty -- "REGISTERED_AT {since, until}" --> Address
    Person -- "DIRECTOR_OF {mandate, since}" --> LegalParty
    LegalParty -- "SUBSIDIARY_OF {pct}" --> LegalParty
    Broker -- PLACED --> Policy
    Broker -- BROKER_COMPANY --> LegalParty
    Person -- APPLIED --> Application
    Application -- FOR_VEHICLE --> Vehicle
    Application -- VIA_BROKER --> Broker
    Application -- RESULTED_IN --> Policy
    Person -- "POSSIBLY_SAME {score, n_pairs, reasons}" --> Person
```

Rôles de `INVOLVED_IN` : `claimant` (l'assuré qui déclare), `driver`, `third_party`,
`witness`, `passenger`, `expert` (un `Person` de clé `EXP-…`), `repairer` (un `LegalParty`).
Les lots suivants de la v2 ajouteront `InsuredEntity`, `LossEvent` et leurs arêtes (`COVERS`
vers un bien, `LOCATED_AT`, `OCCURRED_AT`, `PART_OF`).

### Nœuds

| Label | Clé | Source | Propriétés |
|---|---|---|---|
| `Person` | `person_id` | `er.person` + `er.expert` (clé `EXP-…`, G13) | `first_name`, `last_name`, `birth_date`, `n_mentions`, `domains` (systèmes qui la connaissent ; `EXPERT` pour un expert), `rsr_listed`, `rsr_registration_date` |
| `Claim` | `claim_number` | `hub_claim` + `sat_claim_cl_current` + `sat_claim_friss_current` | `incident_type`, `loss_date`, `report_date`, `occurrence_postcode`, `amount_claimed`, `amount_paid`, `severity`, `status`, `closing_date`, `friss_score`, `friss_alerts` (liste) |
| `Policy` | `policy_number` | `hub_policy` + `sat_policy_pa_current` | `product`, `inception_date`, `end_date`, `status`, `cancellation_reason`, `annual_premium` |
| `Vehicle` | `vehicle_id` | `er.vehicle` | `vin`, `plates` (liste), `make`, `model`, `n_mentions` |
| `Address` | `address_id` | `er.address` + `er.building` | `label`, `box`, `building_id`, `postcode`, `building_units`, `n_mentions` |
| `Building` | `building_id` | `er.building` | `label` (le plus fréquent de ses logements), `postcode`, `house_number`, `n_units` (boîtes distinctes vues ; 0 = maison sans boîte), `n_mentions` |
| `LegalParty` | `bce_number` (`0xxx.xxx.xxx`) | `er.company` + `sat_company_graydon_current` | `name`, `legal_form`, `nace_code`, `nace_label`, `founded_date`, `employees`, `equity_eur`, `payment_score`, `status` |
| `Broker` | `broker_code` | `hub_broker` + `sat_broker_pa_current` | `broker_name`, `fsma_number` |
| `Application` | `application_number` | `hub_application` + `sat_application_crm_current` | `application_date`, `product`, `declared_claims_5y`, `status`, `decision_date`, `decision_reason` |

### Arêtes

| Label | De → vers | Source | Propriétés |
|---|---|---|---|
| `INVOLVED_IN` | Person → Claim | `link_claim_party` × `er.person_xref`, et `er.claim_expert` | `role` : claimant, driver, third_party, witness, passenger, expert |
| `INVOLVED_IN` | LegalParty → Claim | `er.claim_garage` (G9) | `role` : repairer ; `method` : `bce` (saisie) ou `name` (nom unique chez Graydon) |
| `ON_POLICY` | Claim → Policy | `link_claim_policy` | |
| `HOLDS` | Person → Policy | `link_policy_holder` × `er.person_xref` | |
| `HOLDS` | LegalParty → Policy | `link_policy_holder` × `link_party_company` | |
| `COVERS` | Policy → Vehicle | `link_policy_vehicle` × `er.vehicle_xref` | |
| `CONCERNS_VEHICLE` | Claim → Vehicle | `link_claim_vehicle` × `er.vehicle_xref` | `role` : claimant, third_party |
| `LIVES_AT` | Person → Address | `er.address_mention` agrégé | `since`, `until`, `sources`, `n_mentions` |
| `RISK_AT` | Policy → Address | `er.address_mention` (`sat_policy_pa`) agrégé | `since`, `until` |
| `IN_BUILDING` | Address → Building | `er.address` | |
| `LIVES_AT` | Person → Building | mentions sans boîte connue (G12) | comme vers Address |
| `RISK_AT` | Policy → Building | idem | `since`, `until` |
| `REGISTERED_AT` | LegalParty → Address | `er.address_mention` (`sat_company_graydon`) agrégé | `since`, `until` |
| `DIRECTOR_OF` | Person → LegalParty | `link_company_director` × `er.person_xref` (G16) | `mandate`, `since` |
| `SUBSIDIARY_OF` | LegalParty → LegalParty | `link_company_owner_company` (G16) | `pct` |
| `PLACED` | Broker → Policy | `link_policy_broker` | |
| `BROKER_COMPANY` | Broker → LegalParty | `link_broker_company` (G13) | |
| `APPLIED` | Person → Application | `link_application_party` × `er.person_xref` (G17) | |
| `FOR_VEHICLE` | Application → Vehicle | `link_application_vehicle` × `er.vehicle_xref` | |
| `VIA_BROKER` | Application → Broker | `link_application_broker` | |
| `RESULTED_IN` | Application → Policy | `link_application_policy` (demandes acceptées) | |
| `POSSIBLY_SAME` | Person → Person | `er.person_match` en `review` (G14) | `score` (max), `n_pairs`, `reasons` |

### Volumes (jeu dev, seed 42)

30 329 nœuds et 50 310 arêtes, chargés en ≈ 12 s (après le lot 0 de la v2).

| Nœuds | | Arêtes | |
|---|---|---|---|
| Person | 5 727 (dont 6 experts) | INVOLVED_IN | 6 642 (5 436 personnes, dont 961 `expert`, + 1 206 `repairer`) |
| Claim | 2 005 | ON_POLICY | 2 005 |
| Policy | 6 605 | HOLDS | 6 605 (6 450 personnes + 155 sociétés) |
| Vehicle | 4 786 | COVERS | 4 385 |
| Address | 4 463 | CONCERNS_VEHICLE | 2 174 |
| Building | 3 726 | LIVES_AT | 5 891 (5 535 → Address + 356 → Building) |
| LegalParty | 170 | RISK_AT | 2 220 (2 169 → Address + 51 → Building) |
| Broker | 43 | IN_BUILDING | 4 463 |
| Application | 2 804 | REGISTERED_AT | 170 |
| | | DIRECTOR_OF | 240 |
| | | SUBSIDIARY_OF | 18 |
| | | PLACED | 5 576 |
| | | BROKER_COMPANY | 43 |
| | | APPLIED | 2 804 |
| | | FOR_VEHICLE | 1 706 |
| | | VIA_BROKER | 2 370 |
| | | RESULTED_IN | 2 646 |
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
  exemple, `HOLDS` part de Person ou de LegalParty, `LIVES_AT` arrive sur Address ou Building.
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
| Claim, Policy, Application | numéro métier (`claim_number`, `policy_number`, `application_number`) | oui |
| LegalParty, Broker | numéro BCE normalisé (affiché `0xxx.xxx.xxx`), code courtier | oui |
| Building, expert (`Person` de clé `EXP-` + md5 de `NOM\|initiale`) | md5 d'une clé déterministe (code postal + rue + numéro ; `NOM\|initiale`) | oui, tant que la standardisation ne change pas |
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
  alphabétique est l'ordre chronologique, donc `c.loss_date >= '2025-01-01'` fonctionne.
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

### G9. Un garage est une société, partie au sinistre

Choix validé avec toi : un garage est un nœud `LegalParty`. Depuis la v2 (G18), il est relié au
sinistre comme toute partie : `(LegalParty)-[:INVOLVED_IN {role: 'repairer', method}]->(Claim)`
(avant : `(Claim)-[:REPAIRED_BY]->(Company)`). Il n'y a pas de label `Garage`.

- AGE n'accepte qu'un seul label par nœud.
- Avec deux nœuds pour un même numéro BCE, les dirigeants du garage (SC14, administrateurs
  communs) ne seraient pas reliés à ses réparations.
- Avec `INVOLVED_IN`, « toutes les parties d'un sinistre » couvre aussi le garage et l'expert ;
  attention au sens : le garage est au départ de l'arête, comme une personne.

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
| Actionnaires personnes (`link_company_owner_person`) | absents de la spec v2 : une personne est reliée à une société par `DIRECTOR_OF` seulement (G16). Restent dans le vault |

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

### G13. Un courtier est un nœud à part ; un expert est une personne

`(Broker)-[:BROKER_COMPANY]->(LegalParty)`, alors qu'un garage **est** un `LegalParty` (G9).

- La différence : un courtier a **sa propre clé métier** dans le vault (`hub_broker`, code
  courtier de POLICY_ADMIN) et ses propres attributs (n° FSMA). Un garage n'a que du texte libre
  dans CLAIMS_SYS (D4) : rien qui mérite un nœud à lui.
- AGE n'accepte qu'un seul label par nœud : une société qui est aussi courtier ne peut pas être
  `LegalParty` et `Broker` à la fois. D'où deux nœuds reliés.
- Les dirigeants de la société du courtier restent atteignables, avec un saut de plus :
  `(:Broker)-[:BROKER_COMPANY]->(:LegalParty)<-[:DIRECTOR_OF]-(:Person)`.
- Choix validé avec toi (2026-12-09) : le courtier reste un nœud à part. Confirmé pour la v2,
  où la spec demande la même chose.

**Experts (révisé en v2, G18).** Le nœud `Expert` a disparu : un expert est un `Person`, relié
par `(Person)-[:INVOLVED_IN {role: 'expert'}]->(Claim)` (avant : `ASSESSED_BY`).

- Sa clé est `EXP-` + l'identifiant ER de l'expert (`er.expert`). Le préfixe garantit qu'elle ne
  croise jamais un `person_id` de l'ER, avec qui elle partage l'index unique de `Person` (G6) ;
  `test_person_keys_do_not_collide_with_experts` le vérifie.
- `domains = ['EXPERT']` le distingue d'un client. Ses noms viennent de la clé `NOM|initiale` :
  `first_name` n'est que l'initiale, CLAIMS_SYS ne donnant presque jamais le prénom complet.
- Un expert n'est **pas** fusionné avec une personne cliente qui porterait le même nom : rien
  dans les sources ne permet de l'affirmer.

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
de l'expert : le graphe y répond par une requête, et compter, comparer, trouver ce qui sort de
l'ordinaire, c'est le travail des scénarios (phase 5). Un compteur figé dans le nœud serait en
plus une deuxième vérité à garder cohérente.

Restent des métadonnées de **résolution** (`n_mentions`, `domains`, `n_units`), qui disent
comment l'ER a construit le nœud et ne se retrouvent pas par une requête sur le graphe.
`Address.building_id`, `postcode` et `building_units` (livraison 1) sont désormais redondants
avec le nœud `Building` : on pourra les retirer si tu le souhaites.

### G16. Sociétés : dirigeants et sociétés mères (Graydon)

- `(Person)-[:DIRECTOR_OF {mandate, since}]->(LegalParty)` : une arête par (personne, société,
  mandat) ; si deux fiches de dirigeant donnent la même personne, on garde la date de début la
  plus ancienne. Les mandats sont ceux de Graydon (`gérant`, `administrateur`, `administrateur
  délégué`). `until` arrive au lot 1 de la v2, avec les mandats datés.
- `(LegalParty)-[:SUBSIDIARY_OF {pct}]->(LegalParty)` : **de la filiale vers la mère** (v2 ;
  avant : `OWNS`, de l'actionnaire vers la société détenue, donc dans l'autre sens). Dans le
  vault, `link_company_owner_company` nomme `owner_company_hk` l'actionnaire (la mère) et
  `company_hk` la société détenue (vérifié dans le DDL). Une arête par paire, avec le **plus
  grand** pourcentage vu (pas la somme : deux fiches d'un même actionnaire ne doublent pas sa
  part).
- Les **actionnaires personnes** ne sont plus dans le graphe (spec v2) ; ils restent dans le
  vault. À rediscuter si un scénario en a besoin.
- Les dirigeants sont des `Person` résolues comme les autres (100 % trouvés dans
  `er.person_xref`) : la même personne peut être dirigeant, conducteur et témoin, et c'est le
  même nœud.

### G17. Les demandes CRM

- `(Person)-[:APPLIED]->(Application)` : le demandeur, résolu par l'ER. Une demande faite sous
  une identité **altérée** peut aboutir à une autre `Person` que la personne d'origine ; quand
  les règles ont hésité, les deux sont reliées par `POSSIBLY_SAME` (G14).
- `(Application)-[:RESULTED_IN]->(Policy)` pour une demande acceptée ; une demande refusée reste sans
  police.
- `declared_claims_5y` est **ce que le demandeur a déclaré**, pas ce que le graphe sait : la
  comparaison des deux est un scénario (phase 5).
- `FOR_VEHICLE` et `VIA_BROKER` relient la demande au véhicule et au courtier.

### G18. Vocabulaire de la spec v2 (lot 0, 2026-12-10)

Choix validé avec toi : le graphe parle le vocabulaire de `PROMPT_POC_v2_scenarios.md`, pour que
tes scénarios s'écrivent avec les mots de la spec.

| Avant (phase 4) | Après (v2) |
|---|---|
| `Company {bce}` | `LegalParty {bce_number}` au format `0xxx.xxx.xxx` (colonne générée de `er.company`) |
| `Company.founding_date` | `LegalParty.founded_date` |
| `(Person / Company)-[:OWNS]->(Company)` | `(LegalParty)-[:SUBSIDIARY_OF]->(LegalParty)`, sens inversé (G16) |
| `(Policy)-[:SOLD_BY]->(Broker)` | `(Broker)-[:PLACED]->(Policy)`, sens inversé |
| `(Application)-[:BECAME]->(Policy)` | `(Application)-[:RESULTED_IN]->(Policy)` |
| `INVOLVES_VEHICLE` | `CONCERNS_VEHICLE` |
| `(Claim)-[:REPAIRED_BY]->(Company)` | `(LegalParty)-[:INVOLVED_IN {role: 'repairer'}]->(Claim)` (G9) |
| `Expert`, `(Claim)-[:ASSESSED_BY]->(Expert)` | `Person` `EXP-…`, `INVOLVED_IN {role: 'expert'}` (G13) |
| rôle `insured` | rôle `claimant` |
| `Policy.start_date`, `termination_reason` | `inception_date`, `cancellation_reason` |
| `Claim.occurrence_date` | `loss_date` |
| `Application.application_id` | `application_number` |

- Le renommage se fait **dans le graphe seulement** (`sql/graph/`). Les systèmes sources gardent
  leur vocabulaire : CLAIMS_SYS dit toujours `insured`, le vault aussi. C'est le rôle d'une couche
  de présentation que de parler la langue métier.
- Ton tuto (`sql/test/tuto_cypher_age.sql`) n'utilisait qu'un de ces noms : le rôle `insured`, à
  la solution de l'Ex 5.4. Tu as choisi de l'adapter toi-même. `tests/graph/test_tuto_compat.py`
  rejoue ses requêtes ancrées et exige des résultats **non vides** (AGE ne signale pas une
  propriété renommée : il renvoie zéro ligne).
- **Effet des experts devenus `Person`** sur les comptages « par personne » : les 6 experts ont
  chacun de 81 à 216 sinistres. Sans filtre, ils occupent les 6 premières places du top 10 de
  l'étape 5a du tuto, et 14 des 20 premières paires de l'étape 7a. Pour ne garder que les
  parties au sinistre : `WHERE NOT 'EXPERT' IN p.domains` (ou filtrer sur `r.role`).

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
    chemins × nœuds. Depuis l'expert le plus chargé (mesuré en phase 4, quand l'expert était
    un nœud `Expert` relié par `ASSESSED_BY`) :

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
make viz ARGS="--legalparty 0217.095.995"            # --policy, --vehicle, --address, --building,
                                                     # --legalparty, --broker, --application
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
