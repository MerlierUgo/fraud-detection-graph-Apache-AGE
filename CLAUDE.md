# CLAUDE.md — POC Fraud detection graph

Projet d'**apprentissage** : reproduire en local une détection de fraude par graphe sur des sinistres
d'assurance (Data Vault → entity resolution → graphe Apache AGE → scénarios → scoring → Streamlit).
Rythme : 1 h/jour pendant 4 semaines. La cible réelle est un assureur belge (Snowflake Data Vault 2.0,
PostgreSQL + AGE, batchs Python sur Kubernetes ordonnancés par UC4/Automic, Streamlit).

## Règles non négociables
1. **Données 100 % synthétiques**, générées par `data_gen/`. Jamais de données client réelles, aucun
   dataset de fraude externe. Seule exception : référentiels publics non personnels
   (communes / codes postaux belges), **non versionnés** (licence non explicite) : téléchargés
   localement par `make ref`, source citée dans `data_gen/reference/README.md`.
2. **Mode apprentissage** — dans `scenarios/`, `scoring/`, et pour les **nouveaux** objets de
   `sql/raw_vault/` de la v2 (hubs / links / satellites ajoutés lot par lot ; l'existant reste) :
   Claude n'écrit PAS l'implémentation. Il livre uniquement des stubs : signature, docstring décrivant
   le scénario / la table, schéma de sortie attendu, test qui échoue. Ensuite : indices progressifs
   (du plus vague au plus précis, sur demande) et relecture du code de l'utilisateur.
   Ne jamais « corriger » un stub en l'implémentant, même si c'est demandé en passant : demander
   confirmation explicite. Partout ailleurs, Claude code normalement.
3. **Stack imposée** : Python 3.11+, SQL, PostgreSQL 16 + Apache AGE
   (`apache/age:release_PG16_1.6.0`, jamais `latest`), openCypher, Streamlit, Docker.
   Pas de Neo4j, pas de Snowflake (simulé dans Postgres). Pas de machine learning.
4. **Une commande par action** : `make up`, `make seed`, `make pipeline`, `make app`, `make test`.
5. **Outillage** : `uv` (jamais `pip` direct), `ruff`, `pytest`, `pre-commit`, config via `.env`
   (tenir `.env.example` à jour ; ne jamais commiter `.env`).

## Garde-fous
- Le schéma `truth` (vérité terrain) n'est **jamais** lu par pipelines, ER, scénarios ou scoring.
  Seuls `data_gen`, le back-test (`backtest/`, `make er-eval`) et `make check-data` y accèdent
  (rôle admin) ; aucune couche du pipeline n'importe `backtest` (testé). Appliqué par la base : le rôle `pipeline` n'a aucun
  droit sur `truth` (testé dans `tests/test_smoke_age.py`).
- Toute connexion AGE passe par `core.db.age_session()` ; toute requête Cypher par `core.db.cypher()`.
  Jamais d'interpolation de valeurs dans le texte Cypher : paramètres `$name` uniquement.
- Limites AGE 1.6 vérifiées (pas de `MERGE … ON CREATE/MATCH SET`, `shortestPath`, `FOREACH`,
  `CALL {}`, multi-label) : voir `docs/age_notes.md` et `tests/test_age_capabilities.py`.
- Générateur déterministe : même `--seed` ⇒ mêmes fichiers (hash du manifeste testé).
- La fraude injectée doit se voir dans la **structure du graphe**, pas dans des montants aberrants.
- Jobs : codes retour 0 OK / 1 bloquant / 2 warning ; idempotents ; `run_id` + `ops.job_runs` ;
  logs JSON structurés.

## Conventions
- Code, identifiants, docstrings : anglais. `docs/` et explications à l'utilisateur : français.
- Data Vault 2.0 : hash MD5 sur business key normalisée, `load_dts`, `record_source`,
  `hash_diff` dans les satellites, insert-only.
- Une couche = un schéma : `stg`, `truth`, `ext`, `raw_vault`, `biz_vault`, `er`, `scoring`, `ops`.
- Data Vault (détail et justifications : `docs/data_vault.md`) : modèle déclaré dans `vault/model.py`,
  DDL commenté dans `sql/raw_vault/` (test de cohérence). Personnes et véhicules = *mentions* par
  système (clé = domaine + id local), fusion uniquement en ER. Pas de clé zéro (super-nœuds dans le graphe).
- ER (`docs/entity_resolution.md`) : recalcul complet à chaque run (tables `er.*` DROP/CREATE, une
  transaction). Standardisation + blocking en SQL, décisions par paire en Python pur
  (`score_pair -> Decision(score, decision, reasons)`). Le back-test (`make er-eval`) seul lit
  `truth` (rôle admin) ; `er/` n'importe jamais `data_gen` (testé). Tests `learning` = xfail tant
  que `person_rules.score_pair` lève `NotImplementedError`.
- Graphe (`docs/graph_model.md`) : modèle déclaré dans `graph/model.py` (un fichier SQL par
  type de nœud / d'arête dans `sql/graph/`, chaque colonne = une propriété), reconstruit en entier
  dans une transaction. Nœuds = entités résolues, jamais des mentions. Arêtes chargées avec
  `MATCH … WHERE a.key = r.src` (pas la forme map : nested loop). Index créés par le chargeur
  (AGE n'en met aucun sur les labels). Dates = texte ISO. En lecture : arêtes orientées et
  labels nommés (`-[e]-` = jointure en OR sans index ; nœud d'arrivée anonyme d'un `[*1..h]` =
  comparé à tous les nœuds, voir `docs/age_notes.md`). Les tests du graphe ne cherchent pas
  les motifs de fraude (c'est la phase 5, côté utilisateur). Vocabulaire de la spec v2 (G18) :
  `LegalParty {bce_number}`, `SUBSIDIARY_OF` (filiale → mère), `PLACED`, `RESULTED_IN`,
  `CONCERNS_VEHICLE`, rôles `claimant` / `expert` (Person `EXP-…`) / `repairer` (LegalParty).
- Scénarios v2 (`PROMPT_POC_v2_scenarios.md`, SC01-SC19b) : vérité `truth.injected_patterns` +
  `truth.legit_traps` (`scenario_code`, correspondance dans `data_gen/scenario_codes.py`).
  Contrat de sortie `scenarios/base.py` (`Hit`), `run(conn, as_of)`. Tests : trouver les motifs
  injectés, ne pas toucher les pièges (`backtest/scenario_eval.py`), xfail tant que
  `NotImplementedError`. `make check-data` vérifie par leurs ids que motifs et pièges sont dans
  le graphe, sans logique de détection.
- Rôles DB : `admin` (bootstrap, back-test), `datagen` (stg/truth/ext), `pipeline` (le reste + graphe).
- Environnement : Windows + Docker Desktop. Fins de ligne LF (`.gitattributes`). Le Makefile
  n'appelle que `uv` et `docker compose` (compatible cmd.exe / PowerShell / bash).
- Postgres exposé sur le port **5433** (5432 souvent occupé localement).
- Les scripts `sql/init/` ne tournent que sur un volume vide : `make reset` après modification.

## Phases
| Phase | Contenu | Qui code |
|---|---|---|
| 0 | Socle Docker + AGE, `core/`, smoke tests | Claude |
| 1 | Générateur synthétique, mocks RSR / Graydon / FRISS | Claude |
| 2 | DDL Data Vault + business vault (fait) | Claude, **chaque choix justifié** dans `docs/data_vault.md` (choix utilisateur 2026-12-07 : découvrir d'abord la structure DV) |
| 3 | Entity resolution | Claude : standardisation, adresses, blocking, clustering, véhicules, sociétés, évaluation (`docs/entity_resolution.md`) ; règles personnes `er/person_rules.py` aussi écrites par Claude à la demande explicite de l'utilisateur (2026-12-08), expliquées section 6 |
| 4 | Chargement du graphe (`docs/graph_model.md`, décisions G1-G18) + `make viz`. Livraisons 1 et 2 faites (commit du 2026-12-09) : Building, LegalParty (garage = rôle `repairer`), Broker (nœud à part + BROKER_COMPANY, G13, choix utilisateur 2026-12-09), Application, POSSIBLY_SAME | Claude, revue utilisateur |
| v2 | IARD entreprises, 19 scénarios (`PROMPT_POC_v2_scenarios.md`), **par lots** (choix utilisateur 2026-12-10). Lot 0 fait le 2026-12-10 : vérité v2, vocabulaire de la spec (G18), `backtest/`, `make check-data`, socle `scenarios/`. Lots 1-5 : sociétés / Graydon daté, biens et événements, réseaux, souscription, auto. Par lot : générateur + stubs raw vault (Claude) → DDL (utilisateur) → ER + graphe (Claude) → stubs de scénarios | Claude ; DDL des nouveaux objets du raw vault : utilisateur |
| 5 | Scénarios + scoring | utilisateur |
| 6 | Jobs, runner UC4, K8s (kind), Airflow | Claude, **très expliqué** (zone faible de l'utilisateur) |
| 7 | Streamlit | Claude |

## Commandes
`make up | down | reset | psql | seed | vault | er | er-eval | graph | viz | pipeline | check-data | app | test | test-unit | lint | fmt | install`
(`make pipeline ARGS=--rebuild` après un `make seed` qui change de seed / profil)
