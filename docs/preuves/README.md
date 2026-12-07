# Preuves de fonctionnement

Captures réalisées sur l'environnement réel (VPS Azure `158.158.54.156`, K3s ; Jenkins et SonarQube sur le même VPS, accessibles par tunnel SSH). Aucune capture ne montre de secret (mots de passe, tokens, clés).

| # | Fichier | Contenu attendu |
|---|---|---|
| 01 | `01-dashboard.png` | dashboard Streamlit public : KPI, carte, date de dernière ingestion |
| 02 | `02-api-docs.png` | Swagger `/docs` |
| 03 | `03-api-health.png` | `/api/health` : `version` = tag du dernier build, `database` et `cassandra` = `ok` |
| 04 | `04-jenkins-stages.png` | Stage View d'un build complet réussi (Checkout → Vérification) |
| 05 | `05-jenkins-tests.png` | rapport JUnit / couverture du build |
| 06 | `06-sonarqube-passed.png` | projet SonarQube, Quality Gate `EFREI-CICD` « Passed », couverture ≥ 80 % |
| 07 | `07-jenkins-quality-gate-failed.png` | build de la branche de test arrêté à l'étape Quality Gate |
| 08 | `08-sonarqube-failed.png` | Quality Gate « Failed » sur la branche de test (condition en échec) |
| 09 | `09-dockerhub-tags.png` | dépôt Docker Hub avec le tag `<BUILD>-<SHA8>` |
| 10 | `10-kubectl.png` | `kubectl get deploy,sts,pods,svc,pvc,ingress -n mobility` |
| 11 | `11-nodetool-status.png` | `nodetool status` : 3 nœuds `UN` |
| 12 | `12-rollback.png` | `scripts/rollback.sh` : retour à la révision précédente, `/api/health` montre l'ancienne version |
| 13 | `13-grafana-ok.png` | dashboard « Urban Mobility — Supervision technique », cluster sain |
| 14 | `14-grafana-degraded.png` | même dashboard pendant l'arrêt d'un nœud Cassandra (2/3) |
| 15 | `15-prometheus-targets.png` | Prometheus → Targets, toutes `UP` |
| 16 | `16-prometheus-alerts.png` | Prometheus → Alerts, règles chargées (et alerte déclenchée pendant la panne) |

Résultats bruts des tests de cohérence Cassandra (exécution réelle du 07/12/2026) : [`cassandra/`](cassandra/).
