# Real-Time Urban Mobility Intelligence

**EFREI — Master 2 DE2 — Intégration continue et déploiement continu — Projet individuel**

Plateforme de suivi de la flotte de véhicules Dott en libre-service à Paris : collecte périodique (Dott GBFS + Open-Meteo), ETL Python/Pandas, stockage PostgreSQL (état courant) et Cassandra (snapshots historisés, RF=3 sur 3 nœuds), API FastAPI, tableau de bord Streamlit, chaîne CI/CD Jenkins → SonarQube → Docker Hub → Kubernetes (K3s sur VPS), supervision Prometheus/Grafana.

> Une modification poussée sur la branche `dev` déclenche Jenkins : tests et couverture, analyse SonarQube et Quality Gate, construction et publication des images versionnées `<build>-<commit>`, déploiement sur le cluster Kubernetes distant, puis vérification que la version servie correspond au commit.

## Liens de livraison

| Élément | Lien |
|---|---|
| Dépôt (fork personnel, branche `dev`) | https://github.com/Ongolo/efrei-real-time-urban-mobility-starter/tree/dev |
| Images Docker Hub | https://hub.docker.com/r/yannickongolo/mobility-backend · https://hub.docker.com/r/yannickongolo/mobility-pipeline · https://hub.docker.com/r/yannickongolo/mobility-frontend |
| Dashboard | http://158.158.54.156/ |
| API (Swagger) | http://158.158.54.156/docs · santé : http://158.158.54.156/api/health |
| Grafana | http://158.158.54.156/grafana |
| Preuves (captures, résultats Cassandra) | [`docs/preuves/`](docs/preuves/) |

> VPS Azure (Spain Central, Standard_D4s_v4, Ubuntu 24.04, K3s). La VM est arrêtée en dehors des démonstrations pour économiser le crédit étudiant : les URL ne répondent que lorsqu'elle est démarrée.

## Architecture

```mermaid
flowchart LR
    S[Dott GBFS + Open-Meteo] --> P[pipeline ETL]
    P --> PG[(PostgreSQL)]
    P --> C[(Cassandra x3<br/>RF=3)]
    PG --> A[API FastAPI]
    C --> A
    A --> D[Dashboard Streamlit]
    PR[Prometheus] -.-> A & P
    G[Grafana] --> PR
```

Détails : [docs/architecture.md](docs/architecture.md). Toute la documentation est indexée dans [docs/README.md](docs/README.md).

| Domaine | Réalisation |
|---|---|
| Collecte et ETL | `data_pipeline/` : reprises exponentielles, validation (types, nulls, doublons, coordonnées, dates), batterie en %, autonomie en km — [docs/data.md](docs/data.md) |
| Stockage | PostgreSQL : état courant remplacé en transaction, agrégats, météo, journal d'ingestion. Cassandra : snapshots par heure et par véhicule/jour |
| API | `backend/` : KPI, distributions, carte, filtres validés, historique Cassandra, health checks, `/metrics` — [backend/README.md](backend/README.md) |
| Dashboard | `frontend/` : 8 KPI, 7 graphiques, carte colorée avec fiche au clic, filtres, cas d'usage « < 20 % », actualisation auto/manuelle — [frontend/README.md](frontend/README.md) |
| Tests et qualité | 124 tests pytest, couverture ≈ 98 %, Quality Gate bloquant (couverture ≥ 80 %, duplication ≤ 3 %, notes A) — [docs/tests-qualite.md](docs/tests-qualite.md) |
| CI/CD | `Jenkinsfile` : Checkout → Préparation → Tests → SonarQube → Quality Gate → Build → Publication → Déploiement → Vérification — [docs/jenkins.md](docs/jenkins.md) |
| Conteneurs | 3 Dockerfiles multi-étapes, utilisateur non root, tags `<build>-<commit>` + labels OCI |
| Kubernetes | `k8s/base/` (Kustomize) : Deployments + Services, StatefulSets PostgreSQL et Cassandra avec PVC, ConfigMap, Secret hors Git, probes, ressources, Ingress — [docs/deploiement.md](docs/deploiement.md) |
| Cassandra | RF=3 sur 3 nœuds, service headless, tests ONE/QUORUM/ALL avec pannes — [docs/cassandra.md](docs/cassandra.md) |
| Supervision | Prometheus (pods, kube-state-metrics, cAdvisor), alertes, Grafana provisionné — [docs/monitoring.md](docs/monitoring.md) |

## Démarrage rapide

### Prérequis

Python 3.13, Docker, Git ; pour la livraison : comptes GitHub et Docker Hub, Jenkins + SonarQube ([ci/](ci/)), un VPS (4 vCPU / 8 Go).

### Tests en local

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest --cov
```

### Application en local (docker compose)

```bash
cp .env.example .env            # remplacer les valeurs « changeme »
docker compose up -d --build    # dashboard http://localhost:8501, API http://localhost:8000/docs
```

### Déploiement sur le VPS

```bash
# une fois : K3s, utilisateur deploy, pare-feu, puis Secret Kubernetes
sudo DEPLOY_USER=deploy DEPLOY_PUBKEY="ssh-ed25519 ..." bash scripts/vps/install_k3s.sh
./scripts/create_secrets.sh
# ensuite : chaque push sur dev, ou manuellement
DOCKERHUB_NAMESPACE=<compte> ./scripts/deploy.sh <tag>
./scripts/rollback.sh            # retour à la version précédente
```

### Tests de cohérence Cassandra (sur le VPS)

```bash
./scripts/cassandra/consistency_tests.sh   # scénarios 0 à 5, journal + tableau dans cassandra-results/
```

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` | `localhost`, `5432`, `mobility`, `mobility` | connexion PostgreSQL |
| `POSTGRES_PASSWORD` | — (**Secret**) | mot de passe PostgreSQL |
| `DATABASE_URL` | — | URL SQLAlchemy complète (prioritaire, utile aux tests) |
| `CASSANDRA_ENABLED`, `CASSANDRA_HOSTS`, `CASSANDRA_PORT`, `CASSANDRA_KEYSPACE`, `CASSANDRA_DC` | `true`, `localhost`, `9042`, `mobility`, `dc1` | connexion Cassandra |
| `CASSANDRA_REPLICATION_FACTOR` | `3` | RF appliqué au keyspace (1 en compose local) |
| `CASSANDRA_WRITE_CONSISTENCY`, `CASSANDRA_READ_CONSISTENCY` | `LOCAL_QUORUM` | niveaux de cohérence de l'application |
| `INGESTION_INTERVAL_SECONDS`, `INGESTION_MAX_RETRIES`, `INGESTION_RETRY_BACKOFF_SECONDS` | `120`, `3`, `2` | planification et reprises |
| `WEATHER_LATITUDE`, `WEATHER_LONGITUDE` | Paris | point météo |
| `PIPELINE_METRICS_PORT` | `9100` | métriques Prometheus du pipeline |
| `API_BASE_URL` | `http://localhost:8000` | URL de l'API pour le dashboard |
| `CORS_ALLOW_ORIGINS` | `http://localhost:8501` | origines autorisées par l'API |
| `APP_VERSION` | injectée au build | version renvoyée par `/api/health` |
| `GRAFANA_ADMIN_PASSWORD` | — (**Secret**) | administrateur Grafana |

## Sécurité

Aucun secret n'est versionné : `.env` est ignoré par Git, le Secret Kubernetes est créé sur le cluster par `scripts/create_secrets.sh`, les credentials Jenkins (Docker Hub, SSH, SonarQube) sont stockés dans Jenkins et utilisés sans être affichés (`--password-stdin`, `withCredentials`). Les images s'exécutent sans privilèges root, l'API Kubernetes n'est pas exposée et Prometheus n'est accessible que par `port-forward`.

## Code réutilisé

- `starter/` : clients Dott GBFS et Open-Meteo et programme de démonstration du starter kit EFREI (réutilisés tels quels par `data_pipeline/extract.py`), ainsi que leurs tests (`tests/test_dott_api.py`, `tests/test_weather_api.py`).
- Les manifests Kubernetes de kube-state-metrics, Prometheus et Grafana s'inspirent des exemples des documentations officielles de ces projets, adaptés au namespace et aux besoins du projet.

---

**Starter kit** : `https://github.com/Santoudllo/efrei-real-time-urban-mobility-starter` — formateur : Alimou Diallo.
