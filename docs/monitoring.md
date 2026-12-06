# Supervision technique : Prometheus et Grafana

## Dashboard métier vs supervision technique

| | Dashboard métier (Streamlit) | Supervision technique (Grafana) |
|---|---|---|
| Public | exploitants de la flotte | équipe technique / DevOps |
| Question | « Quels vélos recharger ? Où sont-ils ? » | « La plateforme fonctionne-t-elle ? » |
| Données | véhicules, batterie, autonomie, météo (API → PostgreSQL) | métriques de fonctionnement (Prometheus) |
| Exemples | véhicules < 20 %, carte, évolution de la batterie moyenne | pods non prêts, nœuds Cassandra, latence API, mémoire |

## Collecte (monitoring/prometheus/prometheus.yml)

| Job | Cible | Métriques principales |
|---|---|---|
| `kubernetes-pods` | pods annotés `prometheus.io/scrape` : API (`:8000/metrics`) et pipeline (`:9100/metrics`) | `mobility_api_http_requests_total`, `mobility_api_http_request_duration_seconds`, `mobility_pipeline_runs_total{status}`, `mobility_pipeline_last_success_timestamp_seconds`, `mobility_pipeline_vehicles_ingested`, `mobility_pipeline_source_errors_total`, `mobility_pipeline_storage_errors_total`, `mobility_cassandra_node_up{host}`, `up` |
| `kube-state-metrics` | état des objets Kubernetes | `kube_pod_status_ready`, `kube_pod_container_status_restarts_total`, `kube_pod_container_resource_limits`, réplicas des Deployments/StatefulSets |
| `kubernetes-cadvisor` | kubelet via l'API server | `container_cpu_usage_seconds_total`, `container_memory_working_set_bytes` |

Cassandra : un pod n'est prêt que si son nœud est `UN` dans `nodetool status` ; `kube_pod_status_ready{pod=~"cassandra-.*"}` reflète donc l'appartenance à l'anneau. En complément, le pipeline publie `mobility_cassandra_node_up{host}`, l'état de chaque nœud vu par le driver de l'application.

## Alertes (monitoring/prometheus/alert-rules.yml)

| Alerte | Détecte |
|---|---|
| `PodNotReady`, `PodRestartingOften` | un pod indisponible ou en boucle de redémarrage |
| `CassandraNodeNotReady`, `CassandraNodeUnreachableFromApp` | une instance Cassandra non joignable |
| `BackendDown`, `ApiHighErrorRate` | API arrêtée ou > 5 % d'erreurs 5xx |
| `IngestionStale` | aucune ingestion réussie depuis 10 minutes |
| `ContainerMemoryHigh` | dégradation des ressources (> 90 % de la limite mémoire) |

## Grafana

- URL : `http://<IP_VPS>/grafana`, identifiants dans le Secret `mobility-secrets` (`GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD`).
- Datasource Prometheus et tableau de bord **« Urban Mobility — Supervision technique »** provisionnés automatiquement (`monitoring/grafana/`).
- Lecture du tableau de bord :
  - **Disponibilité** : instances API, pipeline UP/DOWN, nœuds Cassandra prêts sur 3 (vert = 3, orange = 1–2, rouge = 0), âge de la dernière ingestion, véhicules ingérés, alertes actives ;
  - **Pods et Cassandra** : liste des pods non prêts (vide = tout va bien), état des nœuds vu par le driver, redémarrages ;
  - **API** : débit par route, latence p50/p95, taux d'erreurs ;
  - **Pipeline** : exécutions par statut, durée, erreurs de sources et de stockage ;
  - **Ressources** : CPU et mémoire par pod.

Démonstration conseillée :
- scénario 2 des tests Cassandra (`kubectl scale sts cassandra --replicas=2`) : « Nœuds Cassandra prêts » passe à 2 et, à la collecte suivante, l'état de `cassandra-2` vu par le driver passe à DOWN (alerte `CassandraNodeUnreachableFromApp`) ;
- scénario 5 (isolation par `nodetool disablegossip`) : les pods `cassandra-0` et `cassandra-1` restent en vie mais deviennent non prêts et apparaissent dans « Pods non prêts » (alerte `CassandraNodeNotReady`).

Prometheus n'est pas exposé publiquement : `kubectl -n mobility port-forward svc/prometheus 9090`, puis *Status → Targets* (cibles UP) et *Alerts*.
