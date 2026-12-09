# Data Vault 2.0 — raw vault et business vault

Ce document décrit la couche Data Vault du POC et **justifie chaque choix**. Le code est dans
[vault/](../vault/), le DDL dans [sql/raw_vault/](../sql/raw_vault/) et
[sql/business_vault/](../sql/business_vault/), et les tests dans [tests/vault/](../tests/vault/).

```
make seed       # génère un monde synthétique dans stg / ext
make pipeline   # stg / ext -> raw vault -> business vault   (aujourd'hui = make vault)
make pipeline ARGS=--rebuild   # après un make seed avec un autre seed / profil
```

---

## 1. Pourquoi un Data Vault ?

Chez l'assureur cible, l'entrepôt Snowflake est modélisé en Data Vault 2.0. Les données des
systèmes sources n'y sont ni nettoyées ni fusionnées : elles sont **archivées fidèlement, avec
tout leur historique**, dans une structure standard. Les règles métier (nettoyage,
dédoublonnage, scoring) viennent *après*, dans des couches recalculables.

Pour un projet de détection de fraude, cela apporte trois choses :

| Besoin fraude | Ce que le Data Vault apporte |
|---|---|
| « Que savait-on de ce sinistre le jour où on l'a payé ? » | Historique complet et daté (satellites + PIT) |
| Prouver d'où vient une information (audit, litige) | `record_source` + `load_dts` sur chaque ligne, rien n'est jamais écrasé |
| Changer une règle (ER, scénario) et tout recalculer | Les données brutes restent intactes : on rejoue les couches suivantes |

Position dans l'architecture :

```
stg / ext  ──►  raw_vault  ──►  biz_vault  ──►  er (phase 3)  ──►  graphe AGE (phase 4)
(extractions    (fidèle aux     (vues, PIT,      (qui est qui)       ──► scénarios / scoring
 brutes)         sources)        bridge, règles)
```

---

## 2. Les trois briques

| Brique | Contient | Grain | Change ? |
|---|---|---|---|
| **Hub** | une **clé métier** (ce qui identifie une chose pour le métier) | 1 ligne par clé, pour toujours | jamais : insert-only |
| **Link** | une **relation** entre 2 hubs ou plus | 1 ligne par combinaison de clés | jamais : insert-only |
| **Satellite** | les **attributs descriptifs** d'un hub ou d'un link | 1 ligne par **version** | une nouvelle ligne à chaque changement |

Colonnes techniques présentes partout :

| Colonne | Rôle | Pourquoi |
|---|---|---|
| `<x>_hk` | MD5 de la clé métier normalisée (`char(32)`) | Clé de jointure de taille fixe, calculable **sans lookup** : n'importe quel système peut recalculer le hash à partir de la clé métier (testé dans `test_hash_key_is_md5_of_normalised_business_key`). Les hubs, links et satellites peuvent donc se charger **en parallèle**, sans attendre une séquence. |
| `load_dts` | quand l'information est arrivée | Datation de l'historique (voir D9) |
| `record_source` | système d'origine | Traçabilité (lineage) |
| `hash_diff` | MD5 de tous les attributs (satellites seulement) | Détecter un changement en comparant **un seul** champ au lieu de 15 |

---

## 3. Le modèle

7 hubs, 16 links et 18 satellites :

```mermaid
flowchart LR
    APP[hub_application] --- POL[hub_policy]
    APP --- PARTY[hub_party]
    APP --- VEH[hub_vehicle]
    APP --- BRK[hub_broker]
    POL --- PARTY
    POL --- VEH
    POL --- BRK
    CLM[hub_claim] --- POL
    CLM --- PARTY
    CLM --- VEH
    CLM -- garage --- CO[hub_company]
    BRK --- CO
    PARTY --- CO
    CO -- director --- PARTY
    CO -- owner --- PARTY
    CO -- owner --- CO
```

### Hubs

| Hub | Clé métier | Alimenté par | Pourquoi c'est un hub |
|---|---|---|---|
| `hub_policy` | `policy_number` | PA, CL, CRM | Vraie clé partagée par 3 systèmes |
| `hub_claim` | `claim_number` | CL, FRISS | Vraie clé partagée (FRISS score par numéro de sinistre) |
| `hub_broker` | `broker_code` | PA, CRM | Clé partagée |
| `hub_application` | `application_id` | CRM | Concept métier à part entière (une demande refusée est un signal fraude) |
| `hub_company` | numéro BCE (10 chiffres) | PA (sociétés preneuses, courtiers), CL (garages), Graydon | Identifiant officiel belge, partagé : voir D3 |
| `hub_party` | (`key_domain`, `party_key`) | PA, CL, CRM, Graydon, RSR | Voir D1 |
| `hub_vehicle` | (`key_domain`, `vehicle_key`) | PA, CL, CRM | Voir D2 |

### Links

| Link | Relation | Particularité |
|---|---|---|
| `link_policy_holder` | police → preneur | |
| `link_policy_vehicle` | police auto → véhicule | absent pour les polices habitation (D5) |
| `link_policy_broker` | police → courtier | absent en vente directe (D5) |
| `link_claim_policy` | sinistre → police | |
| `link_claim_party` | sinistre → personne | rôle = *dependent child key* (D6) |
| `link_claim_vehicle` | sinistre → véhicule | rôle = *dependent child key* |
| `link_claim_garage` | sinistre → garage (société) | seulement si la BCE du garage est saisie (D4) |
| `link_application_party / vehicle / broker / policy` | demande → … | `policy` seulement si la demande est acceptée |
| `link_party_company` | preneur société (PA) → société | via la BCE qu'il porte |
| `link_broker_company` | courtier → société | |
| `link_company_director` | société → administrateur | + satellite de link (rôle, date) |
| `link_company_owner_company` | société → société actionnaire | le même hub joue deux rôles (D7) |
| `link_company_owner_person` | société → personne actionnaire | + satellite de link (pourcentage) |

### Satellites

Il y a **un satellite par table source** : `sat_party_pa`, `sat_party_cl`, `sat_party_crm`,
`sat_party_rsr`, `sat_policy_pa`, `sat_claim_cl`, `sat_claim_friss`, etc. Le suffixe indique
la source. La liste complète, commentée, est dans
[sql/raw_vault/03_satellites.sql](../sql/raw_vault/03_satellites.sql).

---

## 4. Les décisions, une par une

### D1. Les personnes sont des « mentions », clé = (domaine, id local)

**Constat.** Aucun système ne partage d'identifiant de personne. PA a son `party_id`, CL a
une ligne par (sinistre, personne, rôle), CRM a une demande, et Graydon et RSR ont leurs
propres identifiants. Il n'y a pas de numéro national, et une même personne a parfois deux
`party_id` dans PA.

**Choix.** `hub_party` contient chaque fiche *telle que chaque système l'a enregistrée*. La
clé métier combine un **code de domaine** (`PA`, `CL`, `CRM`, `GRAYDON_DIR`, `GRAYDON_SH`,
`RSR`) et l'identifiant local. Dans le jargon DV 2.0, c'est un *business key collision
code* : sans lui, `PAP000123` dans PA et un identifiant identique ailleurs produiraient le
même hash.

**Pourquoi ne pas fusionner dès ici ?** Décider que « Jean DUPONT, né le 3/4/1980, PA » et
« J. Dupont, sans date, CL » sont la même personne est une **règle métier probabiliste** :
l'entity resolution de la phase 3. Si on la faisait dans le raw vault :
- une erreur de fusion serait **gravée** dans une couche insert-only ;
- impossible d'améliorer l'algorithme puis de tout recalculer ;
- on perdrait la trace de « qui a dit quoi ».

En Data Vault, le résultat de l'ER sera un **same-as link** (`er` / business vault) qui relie
les mentions à une personne résolue.

**Alternative écartée.** Garder les parties de sinistre seulement en attributs d'un satellite
de `link_claim_party`. Les personnes de CL ne seraient alors pas des clés : l'ER devrait
traiter 6 sources de 6 façons différentes. Avec des mentions uniformes, l'ER lit **un seul**
hub.

### D2. Les véhicules aussi sont des mentions, pas des VIN

Le VIN serait la clé naturelle, mais dans nos sources :
- il **manque** souvent (tiers dans CL) : pas de clé, donc pas de hub ;
- il est **mal saisi** (1 à 3 % de fautes) : chaque faute créerait un faux véhicule, gravé à
  vie dans un hub insert-only.

La plaque n'est pas une clé non plus : en Belgique, **elle suit le propriétaire, pas la
voiture**. Le choix est donc le même que D1 : clé = (domaine, id local). VIN et plaque sont
des attributs, standardisés dans le business vault (`csat_vehicle_std`) puis réconciliés en
phase 3. C'est d'ailleurs le cœur du motif de fraude `VEHICLE_MULTI_CLAIM` : le même VIN sous
plusieurs plaques.

### D3. La BCE est normalisée dans la clé du hub (écart assumé)

**La norme DV 2.0** dit qu'avant le hash, on ne fait sur la clé métier que des *hard rules*
qui ne changent pas le sens : trim et majuscules.

**Constat.** La même société arrive sous la forme `0123.456.749`, `BE0123456749`,
`BE 0123 456 749` ou `123456749` (le 0 initial perdu par un tableur). Avec trim et majuscules
seulement, on aurait 4 hubs pour une société, et aucun lien entre le garage d'un sinistre et
sa fiche Graydon.

**Choix.** On garde les chiffres et on remet le 0 initial (10 chiffres). C'est une
**unification de format**, pas une correction : une BCE avec une faute de frappe resterait une
autre clé, et le chiffre de contrôle n'est pas « réparé ». Le texte brut reste dans les
satellites (`sat_party_pa.bce`, `sat_claim_cl.garage_bce`) pour l'audit.

**Résultat mesuré** (dev, seed 42). Les 106 BCE distinctes saisies dans PA, CL et chez les
courtiers retombent toutes sur l'une des 170 sociétés Graydon
(`test_bce_normalisation_matches_graydon`).

**Pourquoi pas le même traitement pour le VIN ?** Le bruit de la BCE est purement de format.
Celui du VIN contient des fautes et des absences, qu'aucune règle de format ne corrige (D2).

### D4. Garages et experts ne sont pas des hubs

Dans CL, le garage et l'expert sont du **texte libre** (`"Garage Dupont"`,
`"GARAGE DUPONT SRL"`, `"J. Dupont"`). Il n'y a pas de clé métier, donc pas de hub : un hub
sur du texte libre créerait un « garage » par variante d'écriture. Ils restent des attributs
de `sat_claim_cl`.

Seule exception : quand le gestionnaire a saisi la BCE du garage (environ 83 % des cas),
c'est une vraie clé, d'où `link_claim_garage`. Les autres seront reconnus en phase 3 (nom +
adresse).

### D5. Pas de clé zéro : une relation absente = pas de ligne de link

**La pratique DV 2.0 sur Snowflake** : quand une clé est NULL (police sans courtier), on écrit
quand même la ligne de link, vers une clé « zéro » (`0000…`, membre « inconnu »). Les
jointures internes de la couche de restitution restent ainsi complètes.

**Ici, on ne le fait pas**, à cause de la suite du projet : un graphe. Une clé zéro
deviendrait un nœud « courtier inconnu » relié aux 1 029 polices en vente directe, et un nœud
« véhicule inconnu » relié aux 2 220 polices habitation (dev). Ces **super-nœuds artificiels**
relieraient entre eux des milliers de clients sans rapport : exactement le faux signal qu'un
algorithme de détection de communautés prendrait pour un réseau de fraude. En PostgreSQL, un
`LEFT JOIN` suffit pour les cas où on veut « toutes les polices, avec ou sans courtier ».

### D6. Le rôle dans un sinistre est une *dependent child key*

Le rôle (assuré, conducteur, tiers, témoin, passager) **identifie** la relation entre un
sinistre et une personne : « Jean, témoin du sinistre 12 » et « Jean, conducteur du sinistre
12 » sont deux relations différentes, pas deux versions d'une même relation. Il fait donc
partie de la clé du link et **de son hash**. Sans lui, deux lignes qui ne diffèrent que par le
rôle produiraient le même `link_hk` et seraient fusionnées en une seule.

Un satellite, à l'inverse, *décrit* une relation dans le temps : on y mettrait un attribut
qui peut changer sans changer la relation (par exemple un pourcentage d'actionnariat, cf.
`sat_company_owner_person_graydon`).

Dans nos données, `claim_party_id` est déjà unique par (sinistre, personne, rôle) : la
collision ne peut pas se produire aujourd'hui. Mettre le rôle dans la clé reste la
modélisation correcte, et elle protège le jour où la source changerait de grain.

### D7. Un même hub peut jouer deux rôles dans un link

`link_company_owner_company` relie `hub_company` à lui-même : la société détenue
(`company_hk`) et la société actionnaire (`owner_company_hk`). Le nom de colonne porte le
rôle. C'est ce lien qui permet de détecter les **participations circulaires** (motif
`CIRCULAR_OWNERSHIP`).

### D8. Un satellite par source, `hash_diff` défini précisément

**Un satellite par source** : PA, CL et CRM décrivent la même notion (une personne) avec des
qualités et des rythmes différents. Les mélanger dans un seul satellite ferait alterner les
versions (« PA dit X, puis CL dit Y, puis PA redit X ») et créerait de faux changements. Le
découpage par source est la règle DV 2.0.

**Ce qui n'est PAS dans les satellites** : les clés des autres hubs (`holder_party_id`,
`broker_code`…). Ce sont des relations, elles vont dans les links. Exception volontaire : la
BCE brute, gardée pour l'audit de la normalisation (D3).

**Le calcul du `hash_diff`** est le piège classique. Les règles retenues :
1. **NULL → `''`** : en SQL, `'a' || NULL` vaut NULL. Sans `coalesce`, toute ligne avec un
   champ vide aurait un hash NULL, et un « changement » non détectable.
2. **Séparateur `'||'` entre colonnes** : sans séparateur, `('ab','c')` et `('a','bc')`
   auraient le même hash.
3. **Ordre fixe des colonnes** (celui des métadonnées).
4. **Trim, mais pas de passage en majuscules** : une correction de casse est un vrai
   changement de la donnée source, on le garde.

**Règle d'insertion** : une nouvelle version **seulement si son `hash_diff` diffère de la
DERNIÈRE version** de la clé. Comparer à *n'importe quelle* version passée serait faux : une
séquence A → B → A doit produire 3 lignes, car le retour à A est une information (par exemple
un statut rouvert). Testé par `test_satellite_keeps_exactly_the_changes`, qui recompte les
changements directement dans `stg` par une méthode indépendante.

### D9. `load_dts` = date de l'extraction (simulation assumée)

En production, `load_dts` est l'heure de chargement : chaque extraction mensuelle est chargée
le jour où elle arrive, donc `load_dts` ≈ date de l'extraction.

Dans le POC, les 36 extractions sont déjà dans `stg` et on les charge en une fois. Avec
`load_dts = now()`, les 36 mois auraient la même date et l'historique serait perdu. Le
chargeur **rejoue donc les extractions dans l'ordre chronologique**, une transaction par
date, avec `load_dts = date d'extraction` (`file_date` pour FRISS). C'est exactement ce
qu'auraient produit 36 runs mensuels successifs.

**Conséquence visible : le premier système qui voit une clé « gagne » le hub.** Un hub ne
garde que la première apparition d'une clé (`load_dts`, `record_source` de ce moment-là).
FRISS livre un fichier **quotidien** alors que CLAIMS_SYS n'est extrait qu'en fin de mois :
pour environ 97 % des sinistres, c'est donc FRISS qui a vu le numéro en premier, et
`hub_claim.record_source = 'FRISS'`. De même, 744 polices apparaissent d'abord dans CRM (la
demande acceptée porte déjà le numéro de police) avant l'extraction PA. Ce n'est pas un
bug : le hub répond à « depuis quand et par qui connaît-on cette clé ? ». Les données
descriptives, elles, sont dans le satellite de chaque source.

### D10. Pas de clés étrangères en base

Les links ne déclarent pas de `FOREIGN KEY` vers les hubs. Snowflake ne les applique pas, et
la méthode DV 2.0 les évite pour pouvoir charger hubs, links et satellites **en parallèle**.
L'intégrité est garantie par le chargeur (chaque link insère d'abord ses hubs) et
**vérifiée par un test** (`test_links_and_satellites_point_to_existing_keys`).

### D11. Chargement piloté par des métadonnées

Les 41 tables ont des chargements **identiques dans leur forme** : un hub se charge toujours
de la même manière. Plutôt que 100 INSERT écrits à la main, [vault/model.py](../vault/model.py)
décrit *quelle colonne source alimente quel hub, link ou satellite*, et
[vault/loader.py](../vault/loader.py) génère le SQL. C'est ce que font les outils du marché
(dbt + AutomateDV ou datavault4dbt, WhereScape, VaultSpeed), que tu croiseras probablement
chez le client.

Le DDL reste écrit en SQL, commenté et lisible. Un test vérifie qu'il correspond aux
métadonnées, et le job refuse de tourner en cas de divergence.

---

## 5. Exploitation : comment le job se comporte

| Situation | Comportement |
|---|---|
| Premier `make pipeline` | Crée les tables (`CREATE IF NOT EXISTS`), rejoue les 932 batches (36 mois + fichiers FRISS quotidiens) : 20 à 25 s en dev, environ 2 min en `full` |
| `make pipeline` relancé | `ops.vault_batches` sait quels batches (table source, date) sont chargés : 0 batch, environ 4 s (rafraîchissement du business vault) |
| Crash au milieu | Une transaction par date : il ne reste que des batches complets. La relance reprend où ça s'est arrêté |
| `make seed` avec un autre seed / profil, puis `make pipeline` | **Refus, code 1.** `stg.load_control` (hash du jeu de données) ≠ `ops.vault_source`. Le raw vault est insert-only : y charger un 2e monde synthétique mélangerait deux réalités. Message : relancer avec `ARGS=--rebuild` |
| Contrôle qualité non bloquant (ex. sinistre sur une police inconnue de PA) | Chargé quand même, **code 2** (warning), détail dans les logs |

`make` considère tout code ≠ 0 comme un échec. Pour un humain au terminal, `make vault` /
`make pipeline` passent donc par `python -m core.devtools job …`, qui affiche clairement
« finished WITH WARNINGS » puis rend 0. L'ordonnanceur de la phase 6 (UC4, Airflow) appellera
les jobs directement et verra le vrai code 2 (« continuer, mais alerter »).

Chaque exécution a un `run_id`, une ligne dans `ops.job_runs` (statut, code, métriques : lignes
insérées par table, durée) et des logs JSON sur stdout. C'est le socle de la phase 6 (UC4,
Kubernetes).

---

## 6. Business vault

Le raw vault dit *ce que les sources ont dit*. Le business vault ajoute *ce qu'on en déduit*
et ce qui facilite la lecture. Tout y est **recalculable** à partir du raw vault.

| Objet | Type | Rôle |
|---|---|---|
| `biz_vault.<sat>_current` (×18) | vue | Dernière version de chaque clé. Une vue ne peut pas être périmée. |
| `biz_vault.csat_vehicle_std` | vue | *Computed satellite* : plaque et VIN réduits à leurs lettres et chiffres (`1-ABC-123` = `1ABC123`) |
| `biz_vault.snapshot_calendar` | table | Les fins de mois couvertes |
| `biz_vault.pit_policy`, `pit_claim` | tables | **Point-in-time** : pour chaque clé et chaque fin de mois, la version valable à cette date |
| `biz_vault.bridge_claim` | table | Le chemin sinistre → police → preneur / courtier / véhicule, pré-joint |

### La PIT, avec un exemple

Question : « quel était le statut de chaque sinistre au 30/06/2024 ? » Sans PIT, il faut,
pour chaque sinistre et chaque satellite, chercher « la dernière version ≤ date ». Avec la
PIT, c'est une **équi-jointure** :

```sql
SELECT h.claim_number, s.status, s.amount_paid, f.friss_score
FROM biz_vault.pit_claim p
JOIN raw_vault.hub_claim h       ON h.claim_hk = p.claim_hk
JOIN raw_vault.sat_claim_cl s    ON s.claim_hk = p.claim_hk AND s.load_dts = p.sat_claim_cl_ldts
LEFT JOIN raw_vault.sat_claim_friss f
                                 ON f.claim_hk = p.claim_hk AND f.load_dts = p.sat_claim_friss_ldts
WHERE p.snapshot_date = '2024-06-30';
```

Pour la fraude, c'est essentiel en **back-test** : un scénario doit être évalué avec ce qu'on
savait *à l'époque*, pas avec des informations arrivées après (fuite temporelle).

Une valeur NULL dans la PIT signifie « pas encore de version à cette date ». Snowflake utilise
plutôt un *ghost record* (une ligne vide à date 1900) pour garder des jointures internes. En
PostgreSQL, un `LEFT JOIN` fait le même travail.

### Pourquoi la PIT et le bridge sont des tables reconstruites à chaque run

Ils sont **dérivés** : `TRUNCATE` + `INSERT` à la fin de chaque chargement, dans une seule
transaction (un lecteur ne les voit jamais vides). Ce ne sont jamais des sources de vérité.

---

## 7. Correspondance avec Snowflake (chez le client)

| Ici (PostgreSQL) | Chez le client (Snowflake), typiquement |
|---|---|
| `char(32)` hex MD5 | `BINARY(16)` (MD5 brut) ou `VARCHAR(32)`, parfois SHA-1 / SHA-256 |
| `INSERT … ON CONFLICT DO NOTHING` | `INSERT … WHERE NOT EXISTS` ou `MERGE` (pas de contrainte d'unicité appliquée) |
| Clé primaire sur les hubs | Déclarée mais **non appliquée** : l'unicité dépend du chargement, d'où l'importance des tests |
| Boucle Python sur les dates | Streams + Tasks, ou dbt (modèles incrémentaux AutomateDV) |
| `ops.vault_batches` | Table de contrôle de chargement / audit, souvent alimentée par l'outil d'orchestration |
| Pas de clé zéro (D5) | Clés zéro et ghost records le plus souvent présents : vérifier la convention locale avant de charger le graphe |
| Vues `_current` | Souvent des vues ou des tables matérialisées dans la couche de restitution |

---

## 8. Limites connues (volontaires)

- **Pas de détection des suppressions.** Les extractions sont des deltas : on ne voit pas
  qu'une fiche a été supprimée dans la source. Il faudrait des extractions complètes ou du CDC,
  et un *status tracking satellite*.
- **Pas d'effectivity satellite.** Il servirait à dater le début et la fin d'une relation :
  dans nos données, un preneur, un courtier ou un véhicule ne change jamais sur une police (le
  générateur crée une nouvelle police). Le bridge échouerait bruyamment (clé primaire) si ça
  changeait.
- **Pas de satellite multi-actif** (plusieurs téléphones par personne, par exemple) : les
  sources n'en livrent qu'un.
- **Pas de same-as link** : c'est le livrable de l'entity resolution (phase 3).
- **Rejeu en une fois** des 36 extractions (D9) : en production, un run par mois.

---

## 9. Pour explorer (`make psql`)

```sql
-- l'historique d'une police : prime indexée chaque janvier, puis résiliation
SELECT load_dts::date, status, annual_premium, end_date, termination_reason
FROM raw_vault.sat_policy_pa s JOIN raw_vault.hub_policy h USING (policy_hk)
WHERE h.policy_number = (SELECT policy_number FROM raw_vault.hub_policy LIMIT 1)
ORDER BY load_dts;

-- toutes les mentions d'un même nom de famille, tous systèmes confondus :
-- c'est le point de départ de l'entity resolution
SELECT h.key_domain, h.party_key, s.first_name, s.last_name, s.birth_date, s.postcode
FROM raw_vault.hub_party h
JOIN biz_vault.sat_party_pa_current s USING (party_hk)
WHERE s.last_name ILIKE 'peeters%'
UNION ALL
SELECT h.key_domain, h.party_key, s.first_name, s.last_name, s.birth_date, s.postcode
FROM raw_vault.hub_party h
JOIN biz_vault.sat_party_cl_current s USING (party_hk)
WHERE s.last_name ILIKE 'peeters%';

-- dernier run du job
SELECT job_name, status, return_code, metrics->'duration_s' AS s, started_at
FROM ops.job_runs ORDER BY started_at DESC LIMIT 5;
```
