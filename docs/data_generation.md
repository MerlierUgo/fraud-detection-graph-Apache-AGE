# Générateur de données synthétiques (`data_gen/`)

Tout est **synthétique** et **reproductible** : même `--seed` ⇒ mêmes fichiers, au bit près
(hash SHA-256 par table dans `manifest.json`, testé entre processus).

```bash
make seed                                   # profil dev : 2 000 sinistres, seed 42, chargé en base
make seed ARGS="--profile full --seed 7"    # 20 000 sinistres (~1 min)
make seed-files                             # fichiers seulement, sans base
make profile                                # rapport : volumes, fraude, distributions, bruit observé
```

## 1. Principe : un monde vrai, puis des projections bruitées

```
monde « golden » (propre, en mémoire)        world.py, factory.py
  + faux positifs bénins                      world.py
  + motifs de fraude injectés                 patterns/
  → 3 systèmes sources bruités (stg)          sources.py, noise.py
  → mocks externes (ext)                      external.py
  → vérité terrain (truth)                    truth.py
  → Parquet + manifeste, puis COPY            writer.py, load.py
```

Le monde golden connaît la vérité : qui est qui, qui habite où, quel sinistre est frauduleux.
Les systèmes sources n'en voient qu'une **projection dégradée**, comme en production.

## 2. Volumes (profil dev, seed 42)

| Objet | Volume | Remarque |
|---|---|---|
| Ménages / personnes | ~5 000 / ~11 600 | 80 % des ménages sont clients, les autres apparaissent comme tiers / témoins |
| Polices | ~6 300 | auto + habitation, 60 % antérieures à 2023 (portefeuille existant) |
| Sinistres | ~2 000 | 2023-2025, ~0,14 sinistre par police et par an |
| Fraude | ~3 % des sinistres | `--fraud-rate` = part des sinistres touchés par un motif |

Le profil `full` multiplie tout par 10.

## 3. Réalisme des sinistres

| Type | Médiane du montant | Délai de déclaration médian | Garage |
|---|---|---|---|
| `material_damage` | 2 200 € | 3 j | 90 % (auto) |
| `bodily_injury` | 8 500 € | 10 j | 60 % |
| `theft` | 6 500 € | 1 j | — |
| `glass_breakage` | 550 € | 4 j | 95 % |
| `fire` | 14 000 € | 2 j | — |

- Montants **log-normaux** par type ; saisonnalité hivernale (auto ±30 %, habitation ±15 %).
- Cycle de vie : `open` à la déclaration, puis `closed` (règlement de 65 à 100 % du montant) ou
  `refused` (6 %) après ~40 jours ; encore `open` si la décision tombe après fin 2025.
- Expert si montant > 2 500 € ou dommage corporel.
- Les sinistres **frauduleux gardent des montants plausibles** (un peu au-dessus de la médiane,
  jamais au-delà du p99 des sinistres honnêtes × 1,5) : la fraude se voit dans la **structure**.

## 4. Les trois systèmes sources (`stg`) et leur historique

| Système | Tables | Profil de qualité |
|---|---|---|
| `POLICY_ADMIN` | `pa_party`, `pa_policy`, `pa_vehicle`, `pa_broker` | legacy : MAJUSCULES sans accents, saisie soigneuse, **doublons de parties** (~15 % des personnes multi-polices) |
| `CLAIMS_SYS` | `cl_claim`, `cl_claim_party`, `cl_claim_vehicle` | saisie rapide : fautes, inversions prénom/nom, date de naissance manquante (témoins surtout), adresses FR **ou** NL à Bruxelles, aucune clé personne |
| `CRM_APPS` | `crm_application` | saisie client / courtier ; `declared_claims_5y` = historique **déclaré** |

**Extractions mensuelles en delta** : chaque ligne porte `extract_date` (fin de mois) et
`record_source`. Une ligne apparaît quand l'objet est créé **ou modifié** ce mois-là :

- sinistre : version `open`, puis version `closed` / `refused` ;
- police : création, indexation de la prime chaque 1er janvier, résiliation ;
- partie : déménagement (nouvelle adresse) ;
- demande : `submitted`, puis `accepted` / `refused`.

Plusieurs changements dans le même mois donnent une seule ligne (le dernier état). Les objets
antérieurs à 2023 arrivent dans la première extraction (chargement initial). C'est exactement
ce qu'il faut pour pratiquer `hash_diff`, l'insert-only et les tables PIT en phase 2.

## 5. Bruit (ce que l'entity resolution devra défaire)

Taux par système dans `config.py` (`NOISE`). Constaté sur le profil dev :

| | nom différent du vrai | date de naissance manquante | date différente |
|---|---|---|---|
| `pa_party` | ~2,5 % | 0 % | ~1 % |
| `cl_claim_party` | ~9 % | ~22 % | ~3 % |
| `crm_application` | ~5 % | 0 % | ~2 % |

Types de bruit : faute de frappe (voisin clavier, lettre doublée / supprimée / inversée),
inversion prénom ↔ nom, accents retirés, MAJUSCULES, date ±1 jour / jour↔mois / ±1 an,
rue en FR ou NL à Bruxelles (« Rue de la Loi » / « Wetstraat »), abréviations (« Av. »,
« str. »), boîte collée au numéro (« 12 bte 3 », « 12/3 ») ou **oubliée** (les logements d'un
immeuble fusionnent alors en une seule adresse), commune au lieu de la section
(« Bruxelles » pour Laeken), plaque `1ABC123` / `1 abc 123` / confusion O↔0, I↔1, VIN tronqué,
BCE avec / sans points, sans 0 initial, préfixe `BE`, téléphone en 5 formats.

**Pièges belges réalistes :**
- la **plaque suit le propriétaire**, pas la voiture : seul le **VIN** relie une même voiture
  passée de main en main ;
- les adresses viennent de la liste publique des codes postaux (bpost / IGN, téléchargée par
  `make ref`, non versionnée : voir `data_gen/reference/README.md`), codes postaux et noms FR / NL
  cohérents. Seuls les vrais codes postaux (4 chiffres, 1000-9999) sont utilisés : la liste
  bpost contient aussi des codes spéciaux qui ne sont pas des lieux (612 = courrier pour
  Saint-Nicolas) ;
- n° BCE avec clé de contrôle modulo 97 valide ; VIN avec chiffre de contrôle valide.

## 6. Motifs de fraude injectés (`truth.injected_patterns`)

| Famille | `scenario_code` `pattern_type` | Ce qui est injecté | Ce qui le distingue d'un cas bénin |
|---|---|---|---|
| Entités répétées | SC03 `ADDR_SHARED` | 5 à 9 personnes sans lien s'enregistrent à **la même adresse** (même boîte), prennent une police, 3-4 déclarent | immeuble : boîtes différentes ; famille : même ménage |
| | SC18 `VEHICLE_MULTI_CLAIM` | un même **VIN** assuré par 3-4 détenteurs successifs sans lien, sinistres à chaque fois, **nouvelle plaque** à chaque vente | leasing : même propriétaire (société), même plaque |
| | SC02 `RECURRING_GROUP` | 3 à 5 personnes reviennent ensemble (tiers / témoin / passager) dans les sinistres d'assurés différents | — |
| Timing et rôles | SC05 `QUICK_CLAIM` | vol / incendie 2 à 25 jours après la souscription, déclaré tout de suite | sinistre précoce honnête : isolé, type ordinaire |
| | SC08 `REAPPLY_AFTER_REFUSAL` | refus ou résiliation par l'assureur, puis retour sous **identité altérée** (orthographe, prénom composé, date décalée, nouveau téléphone / e-mail, souvent autre adresse déclarée), `declared_claims_5y = 0`, puis sinistre | — |
| | SC19 `ROLE_SWAP` | A assuré / B tiers, puis quelques mois plus tard B assuré / A tiers | — |
| Position réseau | SC16 `INTERMEDIARY_CLUSTER` | petit courtier : 10-18 polices en quelques mois, ~80 % sinistrées dans les 8 mois, **un seul garage, un seul expert**, puis départ | gros courtier : volume élevé mais taux normal |
| | SC06 `RSR_PROXIMITY` | personne fichée RSR, jamais assurée chez nous, à 1-2 sauts : conducteur, témoin, tiers ou cohabitant | client RSR sans activité suspecte |
| Structure société | SC14 `DIRECTOR_OVERLAP` | 3-4 sociétés récentes, mêmes 1-2 dirigeants de paille, actionnariat en **chaîne** ; le garage du réseau répare les sinistres, un dirigeant conduit dans l'un d'eux | holding familiale : arbre, sociétés actives |
| | SC11 `CIRCULAR_OWNERSHIP` | idem avec actionnariat **circulaire** (A → B → C → A) | |
| Attributs société | SC15 `DISTRESSED_COMPANY` | société en difficulté (fonds propres négatifs, score de paiement < 25) au centre de 4-6 sinistres (garage ou flotte) | société en difficulté sans sinistre |
| | SC01 `MICRO_COMPANY` | micro-société (0-1 salarié, créée quelques mois avant) au centre de sinistres | |
| Graphe global | SC13 `BRIDGE_PERSON` | une personne (témoin / passager) relie **deux réseaux** de fraude distincts | — |

Le signal « demande incohérente avec l'historique du graphe » est porté par
`REAPPLY_AFTER_REFUSAL` : la demande déclare 0 sinistre alors que l'historique existe sous
l'identité réelle.

## 7. Pièges légitimes (`truth.legit_traps`)

Chacun ressemble à la version naïve d'un scénario, pour que « même X ⇒ suspect » ne suffise pas.
Chaque piège et chaque motif injecté porte le **code du scénario** qu'il illustre (`scenario_code`,
SC01 à SC19b). La correspondance est déclarée en un seul endroit, `data_gen/scenario_codes.py`.
Un vrai positif de `injected_patterns` doit être trouvé par son scénario ; un piège de
`legit_traps` portant le même code ne doit pas l'être.
Exemple mesuré (profil dev, seed 42) : la règle « au moins 3 ménages à la même rue + numéro + boîte »
donne ~90 alertes, dont une seule sur de la vraie fraude `ADDR_SHARED` :

| `pattern_type` (piège) | Ressemble à | Différence réelle |
|---|---|---|
| `APARTMENT_BUILDING` | SC03 `ADDR_SHARED` | même rue + numéro, **boîtes différentes**, vrais ménages (mais la boîte est souvent oubliée à la saisie) |
| `COLOCATION` | SC03 `ADDR_SHARED` | 3-4 jeunes adultes sans lien, **même boîte**, mais emménagements dispersés et peu de sinistres |
| `LARGE_HOUSEHOLD` | SC03 `ADDR_SHARED` | famille de 5 ou plus, même ménage |
| `LEASING_FLEET` | SC18 `VEHICLE_MULTI_CLAIM` | conducteurs successifs d'une voiture de société, même plaque |
| `LARGE_BROKER` | SC16 `INTERMEDIARY_CLUSTER` | gros volume, taux de sinistres normal |
| `LARGE_GARAGE` | SC02 `RECURRING_GROUP` | garage présent sur beaucoup de sinistres, volume normal |
| `HOLDING_GROUP` | SC11 `CIRCULAR_OWNERSHIP` | holding → filiales, dirigeants familiaux, arbre sans cycle |
| `DISTRESSED_NO_CLAIMS` | SC15 `DISTRESSED_COMPANY` | aucun sinistre autour |
| `RSR_NO_ACTIVITY` | SC06 `RSR_PROXIMITY` | client fiché RSR, rien de suspect |
| `EARLY_CLAIM_HONEST` | SC05 `QUICK_CLAIM` | sinistre ordinaire peu après la souscription |

## 8. Mocks externes (`ext`)

| Table | Contenu |
|---|---|
| `graydon_company` | toutes les sociétés : BCE, forme, NACE, création, effectif, fonds propres, score de paiement, statut |
| `graydon_director` | mandats (nom, date de naissance publiée dans 70 % des cas) |
| `graydon_shareholder` | actionnaires personnes ou sociétés, % |
| `rsr_registration` | registre Datassur : MAJUSCULES sans accents, fautes occasionnelles ; contient aussi des inconnus |
| `friss_daily` | score FRISS par sinistre (+ un CSV par jour dans `inbound/friss/`) : **signal faible**, pas la vérité |
| `street_register` | mock du registre officiel des rues bruxelloises (UrbIS / BeSt-Address) : chaque rue des communes bilingues en FR et en NL. Référentiel public, sans personne ; dérivé du monde sans tirage aléatoire (il ne change rien d'autre au jeu de données). Utilisé par l'entity resolution |

## 9. Vérité terrain (`truth`) — jamais lue par le pipeline

| Table | Usage |
|---|---|
| `injected_patterns`, `legit_traps` | back-test des scénarios (phase 5) et `make check-data` ; clé `scenario_code` |
| `claim_label` | sinistre frauduleux ou non, motifs associés |
| `entity_map` | enregistrement source (+ version pour les adresses) → entité golden : **évaluation de l'ER** (phase 3) |
| `golden_person`, `golden_address`, `golden_vehicle`, `golden_company` | entités propres |

Le rôle `pipeline` n'a **aucun droit** sur `truth` : la règle est appliquée par la base.

## 10. Garde-fous anti-fuite

- Les numéros de sinistre et de police sont attribués **par ordre chronologique**, après
  l'injection : sinon les fraudes, créées avant les sinistres honnêtes, auraient les plus
  petits numéros.
- Les clés source (`PAP…`, `CLP…`, `APP…`) et les lignes Graydon / RSR sont numérotées par date
  ou par société, jamais dans l'ordre de création.
- Un test vérifie qu'aucun identifiant golden (`PER…`, `ADR…`, `VEH…`) n'apparaît dans `stg` / `ext`.

## 11. Limites connues

- Les motifs peuvent se chevaucher avec du bruit « organique » (deux tiers au hasard à la même
  adresse, etc.) : c'est voulu, cela produit des faux positifs réalistes. Le back-test doit le
  garder en tête.
- Pas de garanties corporelles détaillées, pas de franchise, pas de recours entre assureurs.
- Les noms viennent des listes belges de Faker (`fr_BE`, `nl_BE`) ; les rues sont générées
  (sauf une vingtaine de vraies rues bruxelloises bilingues).
