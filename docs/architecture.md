# Architecture technique

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Sources
        DOTT[Dott GBFS<br/>free_bike_status]
        METEO[Open-Meteo<br/>current]
    end

    subgraph K3s["Cluster Kubernetes K3s (VPS) — namespace mobility"]
        PIPE[pipeline<br/>Deployment x1<br/>ETL Python/Pandas]
        PG[(PostgreSQL<br/>StatefulSet x1)]
        subgraph CASS["Cassandra — StatefulSet x3, RF=3"]
            C0[(cassandra-0<br/>seed)]
            C1[(cassandra-1)]
            C2[(cassandra-2)]
        end
        API[backend<br/>Deployment x2<br/>FastAPI]
        UI[frontend<br/>Deployment x1<br/>Streamlit]
        ING{{Ingress Traefik}}
        PROM[Prometheus]
        KSM[kube-state-metrics]
        GRAF[Grafana]
    end

    DOTT --> PIPE
    METEO --> PIPE
    PIPE -- état courant + agrégats --> PG
    PIPE -- snapshots historisés<br/>LOCAL_QUORUM --> CASS
    PG --> API
    CASS -- historique véhicule --> API
    API --> UI
    ING -- / --> UI
    ING -- /api /docs --> API
    ING -- /grafana --> GRAF
    PROM -. scrape /metrics .-> API
    PROM -. scrape :9100 .-> PIPE
    PROM -. scrape .-> KSM
    GRAF --> PROM
```

```mermaid
flowchart LR
    DEV[git push<br/>branche dev] --> GH[GitHub<br/>fork personnel]
    GH -- webhook --> J[Jenkins]
    J --> T[Tests pytest<br/>+ couverture]
    T --> S[SonarQube<br/>Quality Gate]
    S -- Passed --> B[docker build x3]
    B --> H[Docker Hub<br/>tag BUILD-COMMIT]
    H --> D[ssh VPS<br/>scripts/deploy.sh]
    D --> K[kubectl apply<br/>rollout status]
    K --> V[Vérification<br/>/api/health = version]
```

## Composants

| Composant | Technologie | Rôle | Objet Kubernetes |
|---|---|---|---|
| `data_pipeline/` | Python, Pandas, requests | Collecte toutes les 120 s, nettoyage, chargement | Deployment (Recreate, 1 réplica) |
| `backend/` | FastAPI, SQLAlchemy, cassandra-driver | API REST documentée (`/docs`), `/metrics` | Deployment (2 réplicas, RollingUpdate) |
| `frontend/` | Streamlit, Plotly, Folium | Tableau de bord métier | Deployment |
| PostgreSQL 16 | — | Données courantes, agrégats, météo, journal | StatefulSet + PVC |
| Cassandra 4.1 | — | Snapshots historiques, RF=3 | StatefulSet 3 réplicas + service headless + PVC par pod |
| Prometheus / Grafana | — | Supervision technique | Deployments + PVC |
| `mobility_core/` | Python | Règles métier et schéma SQL partagés | (bibliothèque) |

## Choix technologiques

- **Streamlit** pour le dashboard (option A) : même langage que le reste du projet, tests possibles avec `streamlit.testing.AppTest`, ce qui permet d'inclure le dashboard dans la couverture SonarQube.
- **K3s** sur un VPS : distribution Kubernetes certifiée, légère, qui fournit Traefik (Ingress) et `local-path` (StorageClass pour les PVC).
- **Kustomize** (intégré à `kubectl`) plutôt que Helm : manifests lisibles, un overlay généré au déploiement fixe le tag d'image.
- **Une seule source de vérité** pour les règles métier (`mobility_core/rules.py`) : seuils de batterie, couleurs, statut et règle de disponibilité sont utilisés à l'identique par le pipeline, l'API et le dashboard.

## Organisation du dépôt

```text
mobility_core/        règles métier, schéma PostgreSQL, lecture de la configuration
starter/              clients HTTP Dott et Open-Meteo du starter kit (réutilisés)
data_pipeline/        extract.py, transform.py, load_postgres.py, load_cassandra.py, run.py, Dockerfile
backend/app/          main.py (routes), repository.py (SQL), schemas.py, dependencies.py ; Dockerfile
frontend/             app.py (Streamlit), dashboard_utils.py, api_client.py ; Dockerfile
database/cassandra/   schema.cql (keyspace RF=3, tables)
tests/                tests pytest (ETL, API, dashboard, clients)
k8s/base/             manifests Kubernetes + kustomization.yaml
monitoring/           configuration Prometheus, règles d'alerte, provisioning et dashboard Grafana
scripts/              deploy.sh, rollback.sh, create_secrets.sh, vps/install_k3s.sh, cassandra/consistency_tests.sh
ci/                   image Jenkins, stack Jenkins + SonarQube, script du Quality Gate
Jenkinsfile, sonar-project.properties, docker-compose.yml
```

Le fichier `docs/architecture.png` est le schéma indicatif fourni par le starter kit (il mentionne React ; ce projet a retenu Streamlit).
