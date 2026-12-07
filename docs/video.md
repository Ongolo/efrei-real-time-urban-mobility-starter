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

## Script oral (≈ 10 min)

**0:00 — Projet.** « Je collecte toutes les 2 minutes la position et la batterie des ~5 200 vélos Dott à Paris (GBFS) et la météo (Open-Meteo). Le pipeline nettoie les données, remplace l'état courant dans PostgreSQL en une transaction, et historise chaque collecte dans Cassandra. Une API FastAPI les expose, un dashboard Streamlit les affiche. »

**1:00 — Dashboard.** Ouvrir `http://<IP>/`. « 8 KPI, la carte, la date de dernière ingestion. » Cocher *batterie < 20 %* : « la règle : critique < 20 %, faible < 40 % ; disponible = ni désactivé ni réservé, c'est une estimation, pas une garantie commerciale. »

**2:30 — API.** `/docs`, `GET /api/vehicles/critical`, `/api/health` : « la version renvoyée est le tag de l'image : je sais exactement quel commit tourne. »

**3:30 — CI.** Petit commit sur `dev`, `git push`. « Jenkins scrute le dépôt toutes les 5 min (il n'est pas exposé sur Internet, donc pas de webhook). » Montrer les étapes : tests dans `python:3.13-slim`, SonarQube, Quality Gate, build des 3 images en parallèle, push, déploiement SSH, vérification de la version.

**5:00 — Qualité.** SonarQube : couverture ~99 %, Quality Gate `EFREI-CICD` (couverture ≥ 80 %, duplication ≤ 3 %, notes A). « Sur la branche `test-quality-gate`, j'ai ajouté du code dupliqué non testé : le pipeline s'arrête au Quality Gate, aucune image n'est publiée. »

**6:00 — Docker Hub.** Les 3 dépôts `yannickongolo/mobility-*`, tag `<BUILD>-<SHA8>` = numéro de build + commit. « Images non root, multi-étapes, sans secret. »

**6:45 — Kubernetes.** `kubectl get deploy,sts,pods,svc,pvc,ingress -n mobility`. « K3s sur une VM Azure ; Traefik en Ingress ; secrets créés hors Git. » `./scripts/rollback.sh --history` puis expliquer `rollout undo` (testé : retour à `0-129034ba`).

**7:45 — Cassandra.** `nodetool status` : 3 nœuds UN ; keyspace `NetworkTopologyStrategy`, `dc1: 3`. « RF = nombre de copies, fixé par keyspace ; CL = nombre de réplicas qui doivent répondre, choisi par requête. » En direct : `kubectl scale sts cassandra --replicas=2`, `CONSISTENCY ALL` échoue (*Unavailable, alive_replicas 2*), `QUORUM` réussit. Montrer le tableau `docs/cassandra.md` : 35 opérations conformes, et la lecture périmée `v1` en ONE puis `v2` en QUORUM (cohérence à terme, R+W > RF). Remettre `--replicas=3`.

**9:15 — Supervision.** Grafana « Urban Mobility — Supervision technique » (nœuds Cassandra, latence API, ingestion) ; Prometheus Targets toutes UP, alertes. « Le dashboard métier parle de vélos ; la supervision parle de la santé de la plateforme. »
