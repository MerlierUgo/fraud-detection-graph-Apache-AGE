# Entity resolution (phase 3)

Ce document décrit l'entity resolution (ER) du POC et **justifie chaque choix**. La
section 6 explique en détail les règles de matching des personnes.

```
make pipeline   # vault puis ER (aujourd'hui : make vault + make er)
make er-eval    # back-test contre la vérité terrain -> reports/er_eval.md
uv run pytest tests/er/test_person_rules.py   # tes tests, paire par paire
```

Code : [er/](../er/). SQL : [sql/er/](../sql/er/). Tests : [tests/er/](../tests/er/).

---

## 1. Le problème

Le raw vault contient **12 627 fiches de personnes**, mais seulement **≈ 5 500 personnes
réelles** (dev, seed 42) :
- chaque système a sa propre fiche : la même personne est preneur dans PA, conductrice dans
  CL, demandeuse dans CRM ;
- un même système peut avoir **plusieurs fiches** pour une seule personne : CL en crée une par
  sinistre, et PA contient des doublons ;
- et les fiches ne se ressemblent pas exactement : fautes de frappe, prénom et nom inversés,
  date de naissance décalée, adresse en FR dans un système et en NL dans l'autre.

L'ER décide **quelles fiches désignent la même chose réelle**. C'est la fondation de tout le
reste :

| Erreur d'ER | Conséquence dans le graphe de fraude |
|---|---|
| **Lien manqué** : deux fiches de la même personne restent séparées | Le fraudeur qui revient sous une identité légèrement modifiée (motif `REAPPLY_AFTER_REFUSAL`) passe inaperçu |
| **Fusion à tort** : deux inconnus fusionnés en une personne | Un **faux réseau** apparaît : deux familles sans lien semblent partager un membre |

On mesure la première erreur par le **rappel**, la seconde par la **précision**. En fraude, une
fusion à tort est souvent plus grave qu'un lien manqué : elle accuse des innocents.

---

## 2. Vocabulaire

| Terme | Sens ici |
|---|---|
| **mention** | une fiche dans un système (une clé de `hub_party`, une adresse dans une version de satellite) |
| **entité** | la chose réelle (personne, logement, véhicule) que plusieurs mentions décrivent |
| **xref** | lien mention → entité (`er.person_xref`) : le *same-as link* du Data Vault |
| **standardisation** | mettre les valeurs sous une forme comparable (`Chloé` → `CHLOE`, `0495/50.44.24` → `+32495504424`) |
| **blocking** | ne proposer que des paires plausibles au lieu de toutes les paires |
| **règles** | la décision sur **une** paire : match / à revoir / non-match, avec un score et des raisons |
| **clustering** | passer des décisions sur des paires à des groupes (entités) |

---

## 3. Le pipeline et qui fait quoi

```
raw vault / business vault
   │  10 adresses        (SQL)    standardisation, rues FR/NL, bâtiments et logements   Claude
   │  20 mentions        (SQL)    une ligne standardisée par fiche de personne           Claude
   │  30 blocking        (SQL)    paires candidates                                      Claude
   │     RÈGLES          (Python) er/person_rules.score_pair, paire par paire            Claude*
   │     clustering      (Python) union-find contraint -> er.person, er.person_xref      Claude
   │  40 véhicules       (SQL + Python er/vehicle_rules.py : l'exemple commenté)         Claude
   │  50 sociétés, garages des sinistres, experts (SQL)                                  Claude
   ▼
schéma er  ──►  graphe AGE (phase 4)
```

\* initialement ta partie, écrite par Claude à ta demande et expliquée en section 6. Si
`score_pair` lève `NotImplementedError`, le job tourne quand même : chaque fiche reste sa
propre personne, et le job se termine avec un **warning** (code 2).

---

## 4. Les décisions, une par une

### E1. L'ER est une règle métier, recalculée entièrement à chaque run

L'ER **interprète** les données : elle n'a pas sa place dans le raw vault (voir
[data_vault.md](data_vault.md), D1). Toutes les tables `er.*` sont **supprimées, recréées et
remplies dans une seule transaction** à chaque run :
- mêmes données + mêmes règles = même résultat, sans état caché ;
- une règle améliorée s'applique à tout l'historique au prochain run ;
- un run qui échoue laisse le résultat précédent intact, et un lecteur ne voit jamais une ER à
  moitié construite.

Le volume le permet (environ 8 s en dev). À l'échelle d'un assureur, on passerait à une ER
incrémentale, nettement plus complexe.

### E2. Standardisation en SQL, dans des fonctions `IMMUTABLE`

Voir [sql/er/00_functions.sql](../sql/er/00_functions.sql) : `er.std_name`, `er.std_phone`,
`er.std_street`, `er.house_number`, `er.house_box`, `er.std_company_name`.

- **En SQL** : ces transformations s'appliquent à des colonnes entières. Snowflake, chez le
  client, a les mêmes outils natifs (`EDITDISTANCE`, `JAROWINKLER_SIMILARITY`, `SOUNDEX`).
- **Extensions** `fuzzystrmatch` (phonétique), `pg_trgm` et `unaccent` : elles sont *trusted*
  en PostgreSQL 16, donc le rôle `pipeline` les installe lui-même, sans superutilisateur. On les
  met dans le schéma `er` pour qu'elles appartiennent à cette couche.
- **`IMMUTABLE`** : même entrée ⇒ même sortie, quel que soit l'appelant. C'est indispensable
  pour indexer et pour reproduire un résultat.

### E3. Un registre des rues bilingues pour Bruxelles (mock d'UrbIS)

**Le problème.** À Bruxelles, la même adresse s'écrit « Rue de la Loi 16 » ou « Wetstraat 16 ».
CL l'écrit dans l'autre langue dans 30 % des cas. Environ 16 % des adresses sont à Bruxelles,
donc 3 à 5 % des adresses étaient touchées.

**Ce qui ne marche pas.** Un dictionnaire de types de voies (rue ↔ straat) ne traduit ni
« de la Loi » ↔ « Wet », ni « de l'Église » ↔ « Kerk ». Réutiliser les listes internes du
générateur serait **tricher** : l'ER connaîtrait les règles de la simulation.

**Ce qu'on fait.** Dans la réalité, la Région bruxelloise publie le registre officiel de ses
rues dans les deux langues (**UrbIS**, aujourd'hui **BeSt-Address** au niveau fédéral). Le
générateur produit donc un **mock** de ce registre (`ext.street_register`), comme il produit
Graydon. Il ne contient que des noms de rues, aucune personne. L'ER l'utilise via
`er.street_alias` : les deux orthographes d'une rue partagent une même clé.

C'est un changement par rapport à ce que j'avais annoncé (« un petit dictionnaire de types de
voies ») : la mesure a montré que ça ne suffisait pas.

### E4. Adresses : deux niveaux, bâtiment et logement

Une adresse se résout de façon **déterministe**, sans comparaison floue. Dans nos données, le
bruit sur les adresses est un bruit de **format** et de **langue**, pas de fautes de frappe.
Sur des données réelles, il faudrait ajouter une étape de similarité sur la rue.

- **Bâtiment** = code postal + rue (clé indépendante de la langue) + numéro (`41C` compris).
- **Logement** = bâtiment + boîte (`12 bte 3`, `12/03` et `12 b3` donnent tous la boîte `3`).

**Le cas de la boîte oubliée.** Une fiche sans boîte dans un bâtiment qui a plusieurs boîtes
ne peut pas être placée dans un logement : elle n'a qu'un `building_id` (3,6 % des adresses).
C'est voulu. La forcer dans un logement serait deviner. C'est aussi ce qui rend l'adresse
partagée naïve trompeuse : 8 personnes « à la même adresse » peuvent être 8 voisins d'immeuble
(motif bénin `APARTMENT_BUILDING`). Le niveau logement permet de faire la différence.

Grain : **une adresse par version de satellite**, avec sa période de validité (`load_dts`,
`valid_to`). Le graphe aura besoin de « habitait là de … à … ».

### E5. Une mention de personne garde tout son historique d'adresses

`PersonMention.address_ids` contient **toutes** les adresses connues pour la fiche, pas
seulement l'actuelle. Une partie de sinistre saisie en 2023 doit pouvoir être comparée à
l'adresse PA valable en 2023, même si la personne a déménagé depuis.

### E6. Blocking : 8 clés, mesuré séparément

Comparer 12 627 fiches deux à deux ferait 80 millions de paires. Le blocking propose
**17 773 paires** à partir de clés bon marché :

| Clé | Rattrape |
|---|---|
| naissance + nom phonétique | fautes de frappe dans le nom (`PEETERS` = `PIETERS` en *double metaphone*) |
| naissance + prénom phonétique | faute dans le nom de famille |
| naissance + {prénom, nom} dans n'importe quel ordre | prénom et nom inversés |
| téléphone, e-mail | tout le reste différent (déménagement, faute) |
| bâtiment + nom phonétique | témoins sans date de naissance |
| code postal + nom + initiale | adresse non résolue, pas de date de naissance |
| {prénom, nom} phonétiques seuls | registres externes (Graydon, RSR) sans adresse |

Les blocs de plus de 50 fiches sont ignorés (noms très courants) : ils produiraient des
milliers de paires presque toutes fausses, et les autres clés couvrent ces personnes.

**Le blocking recall est mesuré à part : 99,97 %.** C'est la part des vraies paires que le
blocking rend atteignables. **Une paire que le blocking ne propose pas ne peut jamais être
trouvée**, quelles que soient les règles. Si un lien manque dans le rapport, il indique
« NOT a candidate (blocking) » (problème de blocking) ou la décision des règles.

### E7. Les règles sont une fonction Python pure

`score_pair(a, b) -> Decision`, sans accès à la base. C'est un écart avec le « tout SQL »
annoncé au départ, voulu pour trois raisons :
- **testable paire par paire** (`tests/er/test_person_rules.py`) : on écrit le cas des jumeaux,
  on voit la décision ;
- **lisible** : une suite de règles commentées, plutôt qu'une requête de 200 lignes ;
- **transposable** : Snowflake exécute du Python (UDF Python, Snowpark).

La standardisation et le blocking restent en SQL, où ils sont naturels.

### E8. Trois décisions, et toujours des raisons

- `match` : les deux fiches sont fusionnées ;
- `review` : elles ne sont pas fusionnées et restent **visibles pour un analyste** (Streamlit,
  phase 7). C'est l'issue honnête quand les preuves manquent ;
- `non_match` : elles ne sont pas fusionnées, **et le clustering refusera toute fusion
  indirecte** qui les réunirait (E9).

Chaque décision porte des **raisons** (`DOB_EXACT`, `LAST_NAME_FUZZY`…), stockées dans
`er.person_match`. Un enquêteur doit pouvoir répondre à « pourquoi ces deux fiches sont-elles
la même personne ? » : une décision inexplicable ne tient pas dans un dossier de fraude.

### E9. Un clustering qui refuse le chaînage

Si A≈B et B≈C, la fusion transitive met A et C ensemble, même si A et C sont clairement deux
personnes (un père et son fils, par exemple). C'est le **chaînage** : un seul lien faible suffit
à coller deux groupes entiers.

[er/cluster.py](../er/cluster.py) fusionne **les preuves les plus fortes d'abord** (score
décroissant) et **refuse une fusion** si un membre d'un groupe a été jugé `non_match` avec un
membre de l'autre. Testé dans `tests/er/test_cluster_and_vehicle_rules.py`.

### E10. Véhicules : la plaque suit le propriétaire

[er/vehicle_rules.py](../er/vehicle_rules.py) est l'**exemple commenté** du contrat. Lis-le
avant [er/person_rules.py](../er/person_rules.py).

- Même VIN ⇒ même voiture. Un VIN à une lettre près, de même marque, ⇒ même voiture (faute de
  frappe).
- Deux VIN différents ⇒ deux voitures, **quelle que soit la plaque**.
- Même plaque **et** marque ou modèle différents ⇒ la **voiture suivante** du même propriétaire
  (la plaque belge suit la personne).
- Même plaque **et même police** ⇒ même voiture. Une police auto couvre un seul véhicule. C'est
  une preuve de **contexte**, qui ne vient pas des attributs du véhicule : elle a fait passer
  le rappel de 85 % à 99 %.

### E11. Sociétés, garages et experts

- **Sociétés** : déjà résolues par la BCE dans le raw vault (normalisation D3).
- **Garage d'un sinistre** : par BCE quand le gestionnaire l'a saisie. Sinon, par le nom
  (sans forme juridique) comparé aux noms Graydon, **seulement si un seul nom correspond**. Un
  nom ambigu reste non résolu plutôt que deviné. Résultat : 99 % des sinistres avec garage,
  0 erreur.
- **Experts** : texte libre (« D. Navez », « NAVEZ Danièle », « Danièle Navez »), ramené à la
  clé `NOM|initiale`. Les 6 experts sont retrouvés sans erreur.

### E12. Identifiants déterministes, mais pas éternels

L'identifiant d'une entité est le hash de la plus petite clé de ses mentions. Le même run sur
les mêmes données donne les mêmes identifiants (testé). En revanche, **quand deux entités
fusionnent, l'une des deux change d'identifiant**. Ce sera un sujet en phase 7 : un retour
d'analyste attaché à une personne doit survivre à une fusion. Les vrais systèmes ER gardent pour
ça une table d'identifiants persistants.

### E13. L'évaluation lit la vérité, le pipeline jamais

`make er-eval` ([er/evaluate.py](../er/evaluate.py)) tourne avec le rôle **admin**, le seul
qui peut lire `truth`. Les jobs tournent avec `pipeline`, qui ne peut pas (garanti par la base).
Un test vérifie aussi que le code de `er/` n'importe jamais `data_gen`.

Les métriques sont **par paires** : parmi les paires mises ensemble, combien sont justes
(précision) ; parmi les vraies paires, combien sont retrouvées (rappel). Elles sont calculées à
partir des tailles de groupes (Σ n(n−1)/2), sans lister les paires. Le rapport donne aussi le
rappel **par couple de systèmes** (où sont les liens manqués ?), le rappel **sur les personnes
des motifs de fraude** (ce dont dépendront les scénarios), et des exemples de liens manqués et
de fusions à tort.

---

## 5. Résultats actuels (dev, seed 42)

| Entité | Précision | Rappel |
|---|---|---|
| Personnes | 100 % | 94,9 % |
| Personnes des motifs de fraude | 100 % | 85,2 % |
| Véhicules | 100 % | 99,1 % |
| Logements | 99,8 % | 100 % |
| Bâtiments | 99,9 % | 99,9 % |
| Experts | 100 % | 100 % |
| Garages des sinistres | 98,9 % résolus, 0 erreur | |

Blocking recall des personnes : 99,97 %. 5 735 personnes résolues pour 5 477 réelles :
aucune fusion à tort, mais environ 260 personnes restent coupées en deux (surtout Graydon,
voir 6.6).

---

## 6. Les règles personnes, expliquées

**Fichier** : [er/person_rules.py](../er/person_rules.py). Cette partie devait être ton
exercice ; tu m'as demandé de l'écrire (2026-12-08). Elle est commentée ligne par ligne : lis
le code avec cette section à côté. Les tests `learning` (`tests/er/test_person_rules.py`,
`tests/er/test_er_quality.py`) tournent maintenant pour de vrai.

### 6.1 L'idée générale : comparer, mettre son veto, puis peser

`score_pair(a, b)` fait trois choses, dans cet ordre :

1. **Comparer chaque attribut séparément** et réduire les valeurs brutes à un petit verdict
   (`EXACT`, `CLOSE`, `DIFFERENT`, `MISSING`…). Les fonctions `compare_name`,
   `compare_names` et `compare_dob` ne décident rien : elles décrivent.
2. **Les vetos** : une seule contradiction forte suffit à dire `non_match`, quoi que disent les
   autres attributs. Autre prénom, autre nom, autre date de naissance, autre sexe.
3. **Les preuves** : si rien ne contredit, est-ce qu'assez de choses concordent pour fusionner ?
   Les règles sont lues de haut en bas, la première qui s'applique décide.

Pourquoi des **règles en cascade** plutôt qu'un score additif (« +30 points pour le même
téléphone ») ? Parce que chaque décision s'explique en une phrase (« même nom, même date, même
téléphone »), et que les vetos sont absolus : dans un score additif, trois preuves faibles
peuvent compenser une date de naissance différente, et c'est exactement ainsi qu'on fusionne
un père et son fils. Le prix : les seuils sont posés à la main, pas estimés sur les données
(voir Fellegi-Sunter en section 7).

### 6.2 Comparer les noms

| Verdict | Exemple | Comment |
|---|---|---|
| `EXACT` | PEETERS / PEETERS | égalité après standardisation (majuscules, sans accents) |
| `CLOSE` | VAN DAMME / VANDAMME, MEYER / MEIJER | même **clé** : espaces retirés, IJ écrit Y (même son en néerlandais) |
| `CLOSE` | PEETERS / PETERS, MAES / MAS, PETERS / PETRES | **une** faute de frappe (distance OSA ≤ 1), si le nom le plus long a au moins 4 lettres |
| `COMPOUND` | JEAN / JEAN PIERRE | l'un est le début de l'autre, **mot par mot** (JEAN n'est pas le début de JEANNINE) |
| `MISSING` | — / PEETERS | une des deux valeurs est absente : ni pour ni contre |
| `DIFFERENT` | tout le reste | |

- **Distance OSA** (*optimal string alignment*) : nombre minimal de suppressions, insertions,
  substitutions **ou inversions de deux lettres voisines**. Levenshtein compterait
  PETERS → PETRES comme deux opérations ; une inversion est pourtant une seule faute de frappe.
- **Une seule faute tolérée.** À deux fautes, JANSSENS / JACOBS se rapprochent trop. Même à une
  faute, JANSSEN / JANSSENS peuvent être deux familles : c'est pourquoi un nom `CLOSE` ne suffit
  jamais seul, la date de naissance et les contacts doivent confirmer (6.4).
- **Prénom et nom inversés** (`compare_names`) : on compare dans les deux sens (prénom↔prénom
  et prénom↔nom) et on garde l'alignement le moins coûteux. Le sens inversé doit être
  *strictement* meilleur, sinon on signalerait une inversion qui n'a pas eu lieu
  (MARTIN MARTIN). Bonus : la fonction est **symétrique** par construction, car
  `score_pair(a, b)` et `score_pair(b, a)` voient les mêmes deux alignements.

### 6.3 Comparer les dates de naissance

| Verdict | Écart toléré | Pourquoi |
|---|---|---|
| `EXACT` | aucun | |
| `JITTER` | ±1 jour ; jour↔mois (03/04 ↔ 04/03) ; même jour et mois, année ±1 | les trois erreurs de saisie du générateur, qui sont aussi les erreurs réelles les plus fréquentes |
| `JITTER` | 364 à 366 jours | « un an plus tard » calculé en +365 jours tombe un jour à côté autour d'un 29 février : vu dans les identités altérées des fraudeurs |
| `MISSING` | une date absente | 22 % des fiches sinistres, surtout les témoins |
| `DIFFERENT` | tout le reste | **le veto père / fils** |

Ces tolérances sont **calées sur le bruit connu** du générateur. Sur de vraies données, il
faudrait les mesurer : on regarde les paires sûres (même téléphone, même e-mail) et on compte
quels écarts de date on y trouve.

### 6.4 Les vetos (étape 2)

Dans l'ordre :

| Veto | Ce qu'il protège |
|---|---|
| `NO_NAME` : aucune des deux parties du nom d'un côté | une fiche vide ne doit jamais servir de « colle » entre deux personnes |
| prénom `DIFFERENT` | **jumeaux** (même date, même adresse, même nom), époux portant le même nom |
| nom `DIFFERENT` | **voisins**, deux JEAN dans le même immeuble |
| date `DIFFERENT` | **père et fils** homonymes à la même adresse |
| `GENDER_DIFFERENT` (si les deux côtés le connaissent, en pratique PA–PA) | jumeaux mixtes avec un prénom proche |

Un veto rend `non_match`, et le clustering transforme chaque `non_match` en **cannot-link**
(E9) : même si A≈C et C≈B, A et B ne seront jamais dans la même personne. C'est pour cela
qu'on ne rend `non_match` que sur une **contradiction**, jamais sur un simple manque de
preuve.

### 6.5 Les preuves (étape 3)

Rien ne contredit. On calcule :
- `same_contact` : même téléphone **ou** même e-mail. C'est la preuve la plus forte, car
  personnelle et stable (on garde son numéro de portable des années) ;
- `same_dwelling` : un logement en commun dans tout l'**historique** d'adresses des deux fiches
  (E5). Un déménagement ne fait donc pas perdre le lien ;
- `same_building` : un bâtiment en commun (boîte oubliée d'un côté). C'est plus faible : tout
  l'immeuble partage ce bâtiment ;
- `contact_conflict` : les deux côtés ont un téléphone ou un e-mail, et aucun ne concorde.
  C'est un signal **négatif faible** : une autre personne… ou un fraudeur avec un numéro neuf,
  ce qu'un analyste doit justement voir.

Puis, selon la date de naissance :

| Date | Condition | Décision | Score |
|---|---|---|---|
| `EXACT` | même contact | match | 0,98 |
| | même logement ou bâtiment | match | 0,95 |
| | noms exacts, pas de conflit de contact | match (`NAME_AND_DOB_ONLY`) | 0,85 |
| | sinon (homonyme avec d'autres contacts) | **review** | 0,5 |
| `JITTER` | même contact ou même logement | match | 0,88 |
| | même bâtiment, noms exacts, pas de conflit | match | 0,75 |
| | sinon | review | 0,4 |
| `MISSING` | même contact | match | 0,85 |
| | même logement, noms exacts, pas de conflit | match | 0,75 |
| | même logement ou bâtiment, pas de conflit | review | 0,5 |
| | sinon (`NAME_ONLY`) | review | 0,2 |

La logique : **plus la date est fragile, plus il faut de preuves indépendantes**.
- Nom complet + date exacte : la collision est rare, on fusionne même sans rien d'autre, sauf
  si les contacts se contredisent.
- Date abîmée : il faut une confirmation. Une « faute de frappe » d'un jour peut aussi être
  une coïncidence entre deux personnes nées à un jour d'écart.
- Date absente : c'est le cas le plus dangereux pour le piège père / fils. Sans date,
  « JEAN PEETERS à cette adresse » peut être l'un ou l'autre. On ne fusionne que sur un contact
  personnel, ou sur le nom **exact** au **logement exact**. Ce risque est assumé : le test
  autorise `match` ou `review` pour ce cas.

Pourquoi `review` plutôt que `non_match` en bas de tableau ? `non_match` crée un cannot-link
qui empêcherait une fusion juste trouvée par un autre chemin (A sans date ≈ C avec date ≈ B).
`review` ne fusionne pas, mais n'interdit rien.

Les **scores** servent à deux choses : l'ordre des fusions dans le clustering (les preuves
les plus fortes d'abord, E9) et la confiance stockée sur le lien. Seul l'ordre entre eux
compte vraiment, pas leur valeur exacte.

### 6.6 Ce que les règles ratent encore (et pourquoi c'est normal)

D'après `make er-eval` :
- **Graydon** (registre des dirigeants et actionnaires) : rappel de 20 à 70 % selon la paire de
  systèmes. Un actionnaire Graydon n'a ni date de naissance, ni téléphone, ni adresse : il ne
  reste que le nom, donc `NAME_ONLY` → review. Pour faire mieux, il faudrait un **contexte**
  qui n'est pas dans `PersonMention` : « ce dirigeant et cet actionnaire sont liés à la même
  société ». C'est une vraie piste d'amélioration (comme `SAME_POLICY` pour les véhicules).
- **Motifs de fraude (85 %)** : le fraudeur de `REAPPLY_AFTER_REFUSAL` revient avec un nom
  modifié, un nouveau téléphone, un nouvel e-mail et souvent une autre adresse. Il tombe
  volontairement en `review` (date exacte, contacts en conflit). C'est le bon comportement :
  le graphe et les scénarios (phase 5) le retrouveront par d'autres chemins, et l'analyste voit
  la paire en review.
- **Doubles écarts** : une faute dans le nom **et** une date décalée **et** pas de contact
  commun. Un humain hésiterait aussi.

### 6.7 Pour t'approprier les règles

Quelques expériences d'une dizaine de minutes chacune, à mesurer avec `make er` puis
`make er-eval` :
1. **Retire le veto sur la date** (`DobCmp.DIFFERENT`). Combien de fausses fusions
   apparaissent ? Regarde-les dans le rapport : ce sont les pères et fils.
2. **Passe la tolérance de nom à 2 fautes.** Le rappel monte-t-il ? Que devient la précision ?
3. **Transforme `NAME_AND_DOB_ONLY` en review.** Combien de rappel perds-tu ? C'est le prix
   d'une règle prudente.
4. **Ajoute le contexte société pour Graydon** : c'est plus long. Il faut ajouter un champ à
   `PersonMention` et le remplir dans `sql/er/steps/20_person_mentions.sql`.

---

## 7. Limites connues

- **ER complète à chaque run** (E1) : simple et reproductible, mais pas à l'échelle d'un
  assureur.
- **Identifiants instables lors des fusions** (E12).
- **Adresses sans fuzzy** (E4) : suffisant pour notre bruit, insuffisant sur des données
  réelles.
- **Pas de géocodage** : la proximité géographique (même quartier) n'est pas utilisée.
- **Pas d'apprentissage des poids** (pas de ML, règle du projet). Des méthodes statistiques
  (Fellegi-Sunter, EM) estimeraient les poids à partir des données. Elles sont classiques en ER
  et méritent d'être connues.

---

## 8. Pour explorer (`make psql`)

```sql
-- un logement bruxellois écrit en FR par un système et en NL par un autre
SELECT a.street, a.house_number, a.box, a.postcode, a.record_source
FROM er.address_mention a
WHERE a.address_id = (
    SELECT address_id FROM er.address_mention WHERE street_key LIKE 'BXL%'
    GROUP BY address_id HAVING count(DISTINCT er.std_street(street)) > 1 LIMIT 1);

-- un véhicule qui a changé de plaque en changeant de propriétaire (pas une simple faute :
-- les deux plaques diffèrent de plus de 2 caractères)
SELECT vin, plates, make, model, n_mentions FROM er.vehicle
WHERE cardinality(plates) > 1 AND er.levenshtein(plates[1], plates[2]) > 2 LIMIT 5;

-- les décisions des règles véhicules, avec leurs raisons
SELECT decision, reasons, count(*) FROM er.vehicle_match GROUP BY 1, 2 ORDER BY 3 DESC;

-- les bâtiments avec le plus d'habitants « sans boîte »
SELECT b.building_key, b.n_units, count(*) AS without_box
FROM er.address_mention m JOIN er.building b USING (building_id)
WHERE m.address_id IS NULL GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 5;
```
