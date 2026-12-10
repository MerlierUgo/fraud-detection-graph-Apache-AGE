# Fraud detection graph — POC d'apprentissage

Détection de fraude par graphe sur des sinistres d'assurance, reproduite en local avec des données
**100 % synthétiques** : Data Vault (simule Snowflake) → entity resolution → graphe Apache AGE →
scénarios → scoring → application Streamlit. Règles du projet : voir [CLAUDE.md](CLAUDE.md).

## Prérequis (Windows)
- Docker Desktop
- [uv](https://docs.astral.sh/uv/) (installe lui-même Python 3.11)
- GNU make : `winget install ezwinports.make` (rouvrir le terminal ensuite)

## Démarrage
```bash
make install   # dépendances + hooks pre-commit + référentiel codes postaux (make ref)
make up        # PostgreSQL 16 + AGE 1.6 sur localhost:5433 (crée .env depuis .env.example)
make test      # smoke tests AGE, rôles, parseur agtype
make psql      # shell SQL (admin)
make seed      # génère le dataset synthétique (2 000 sinistres) et le charge dans stg / ext / truth
make profile   # rapport sur le dernier dataset généré
make pipeline  # stg / ext -> raw vault -> business vault -> entity resolution -> graphe AGE
make graph     # reconstruit seulement le graphe (≈ 10 s)
make viz ARGS="--claim CL-2023-000012 --open"  # voisinage d'un nœud en HTML -> reports/viz/
make er-eval   # qualité de l'entity resolution contre la vérité terrain -> reports/er_eval.md
make check-data  # chaque motif injecté et chaque piège légitime est bien dans le graphe (par ses ids)
```
`make reset` supprime le volume de données : nécessaire après une modification de `sql/init/`.

`make seed` avec un autre seed / profil remplace le monde synthétique : relancer ensuite
`make pipeline ARGS=--rebuild` (le raw vault est insert-only et refuse de mélanger deux mondes).
`make test` recharge le dataset dev (seed 42) dans `stg` et reconstruit le vault.

## Architecture des schémas
| Schéma | Contenu | Écrit par |
|---|---|---|
| `stg` | extraits bruités des systèmes sources simulés | datagen |
| `truth` | vérité terrain (motifs injectés et pièges légitimes par scénario SC01-SC19b, correspondance entités) — **jamais lue par le pipeline** | datagen |
| `ext` | mocks RSR, Graydon, FRISS | datagen |
| `raw_vault` / `biz_vault` | Data Vault 2.0 | pipeline |
| `er` | entity resolution | pipeline |
| `fraud_graph` | graphe AGE | pipeline |
| `scoring`, `ops` | scores, feedback analyste, suivi des jobs | pipeline |

## État d'avancement
- [x] Phase 0 — socle Docker + AGE, `core/` (connexion, `cypher()`, parseur agtype), tests
- [x] Phase 1 — générateur synthétique : [docs/data_generation.md](docs/data_generation.md)
- [x] Phase 2 — Data Vault 2.0 (raw + business vault), choix justifiés : [docs/data_vault.md](docs/data_vault.md)
- [x] Phase 3 — entity resolution : personnes (P 100 %, R 94,9 %), véhicules, adresses, sociétés ([docs/entity_resolution.md](docs/entity_resolution.md))
- [x] Phase 4 — graphe AGE complet (9 types de nœuds, 18 d'arêtes, 30 k nœuds / 50 k arêtes en ≈ 12 s) et `make viz` ([docs/graph_model.md](docs/graph_model.md))
- [ ] v2 — IARD entreprises, 19 scénarios (SC01-SC19b), par lots :
  - [x] lot 0 — vérité v2 (`injected_patterns` + `legit_traps` par `scenario_code`), vocabulaire de la spec dans le graphe (G18), `make check-data`, socle `scenarios/`
  - [ ] lot 1 — sociétés au centre (Graydon daté, RSR sociétés, LoB)
  - [ ] lot 2 — biens assurés et événements (InsuredEntity, LossEvent)
  - [ ] lot 3 — réseaux et intermédiaires
  - [ ] lot 4 — souscription
  - [ ] lot 5 — auto
- [ ] Phases 5 à 7

Notes techniques sur AGE : [docs/age_notes.md](docs/age_notes.md).
