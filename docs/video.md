# Plan de la vidéo (10 minutes)

| Temps | Séquence | À montrer |
|---|---|---|
| 0:00–1:00 | Présentation | objectif, schéma `docs/architecture.md`, choix Streamlit / K3s |
| 1:00–2:30 | Dashboard métier | URL publique, 8 KPI, carte (clic sur un véhicule), filtre « Uniquement batterie < 20 % », graphiques d'évolution, date de dernière ingestion |
| 2:30–3:30 | API | `/docs`, `GET /api/vehicles/critical`, `/api/health` (version = tag) |
| 3:30–5:00 | CI | petit commit sur `dev` → `git push` → build Jenkins déclenché ; vue des étapes ; rapport de tests JUnit |
| 5:00–6:00 | Qualité | SonarQube : couverture ≥ 80 %, duplication, Quality Gate « Passed » ; montrer la condition qui bloquerait le pipeline |
| 6:00–6:45 | Docker Hub | les 3 dépôts, tag `<BUILD>-<SHA>` identique au commit |
| 6:45–7:45 | Kubernetes distant | `kubectl get deploy,sts,pods,svc,pvc,ingress -n mobility`, rolling update, `./scripts/rollback.sh --history` |
| 7:45–9:15 | Cassandra | `nodetool status`, keyspace RF=3, différence RF / CL, tableau `summary-*.md` des scénarios ; en direct : `kubectl scale sts cassandra --replicas=2` puis `CONSISTENCY ALL` (échec) et `QUORUM` (succès) |
| 9:15–10:00 | Supervision | Grafana (nœuds Cassandra prêts, latence API, ingestion), Prometheus Targets/Alerts, différence avec le dashboard métier |
