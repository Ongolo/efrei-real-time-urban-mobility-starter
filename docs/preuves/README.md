# Preuves de fonctionnement

Toutes les preuves proviennent de l'environnement réel du 07/12/2026 : VPS Azure `158.158.54.156` (K3s), Jenkins et SonarQube sur le même VPS. Aucune ne contient de secret. Le rapport de synthèse est [`RAPPORT.md`](RAPPORT.md).

| # | Fichier | Contenu |
|---|---|---|
| 01 | [`01-dashboard.png`](01-dashboard.png) | dashboard Streamlit public : météo, KPI, carte, dernière ingestion |
| 01b | [`01b-dashboard-filtre-batterie-20.png`](01b-dashboard-filtre-batterie-20.png) | filtre « Uniquement batterie < 20 % » activé (547 véhicules critiques) |
| 02 | [`02-api-docs.png`](02-api-docs.png) | Swagger `/docs` de l'API FastAPI |
| 03 | [`03-api-health.png`](03-api-health.png) | `/api/health` : version = tag déployé, PostgreSQL et Cassandra `ok` |
| 04–06 | [`jenkins/`](jenkins/) | journaux complets des builds `urban-mobility` #2, #3 et #6 (succès de bout en bout : tests, SonarQube, Quality Gate OK, push, déploiement, vérification) |
| 07 | [`07-jenkins-quality-gate-failed.png`](07-jenkins-quality-gate-failed.png) · [`jenkins/jenkins-test-qg-build-1-echec-quality-gate.log`](jenkins/jenkins-test-qg-build-1-echec-quality-gate.log) | branche `test-quality-gate` : pipeline arrêté au Quality Gate |
| 09 | [`dockerhub-tags.md`](dockerhub-tags.md) | tags publiés sur Docker Hub pour les 3 images (relevé via l'API Docker Hub) |
| 10–12 | [`cluster-k3s-etat.md`](cluster-k3s-etat.md) | `kubectl get deploy,sts,pods,svc,pvc,ingress`, `nodetool status` (3 UN), keyspace RF=3, historique de rollback, `/api/health` |
| — | [`cassandra/`](cassandra/) | tests de cohérence ONE/QUORUM/ALL : tableau (35/35 conformes) et journal complet |
| 14 | [`14-grafana-degraded.png`](14-grafana-degraded.png) · [`monitoring/etat-degrade-cassandra-2-sur-3.md`](monitoring/etat-degrade-cassandra-2-sur-3.md) | supervision pendant l'arrêt d'un nœud Cassandra : 2 nœuds, 1 alerte active |
| 15 | [`15-prometheus-targets.png`](15-prometheus-targets.png) | Prometheus → Targets, toutes `UP` |
| 16 | [`16-prometheus-alerts.png`](16-prometheus-alerts.png) | Prometheus → Alerts : 8 règles chargées, toutes inactives après retour du nœud |
