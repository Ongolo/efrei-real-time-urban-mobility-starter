# Rapport de livraison — Real-Time Urban Mobility Intelligence

TP CI/CD — EFREI M2 DE2 · travail individuel · environnement réel du 07/12/2026.

## 1. Liens

| Élément | Lien |
|---|---|
| Dépôt GitHub (fork personnel, branche de travail `dev`) | https://github.com/Ongolo/efrei-real-time-urban-mobility-starter/tree/dev |
| Images Docker Hub | https://hub.docker.com/r/yannickongolo/mobility-backend · https://hub.docker.com/r/yannickongolo/mobility-pipeline · https://hub.docker.com/r/yannickongolo/mobility-frontend |
| Dashboard métier | http://158.158.54.156/ |
| API (Swagger, santé) | http://158.158.54.156/docs · http://158.158.54.156/api/health |
| Grafana | http://158.158.54.156/grafana |

La VM Azure est arrêtée en dehors des démonstrations, pour économiser le crédit étudiant.

L'historique de `dev` a été réécrit le 07/12/2026 pour unifier l'auteur des commits (contenu inchangé). Les tags `0-129034ba`, `2-c6078b54` et `3-8b93d97e` renvoient aux identifiants d'avant la réécriture ; le build **#6 (`6-f0f25d72`)** correspond au commit actuel `f0f25d72` et c'est la version déployée.

## 2. Ce qui a été réalisé et vérifié

| Exigence | Résultat obtenu | Preuve |
|---|---|---|
| Collecte réelle Dott GBFS + Open-Meteo | ~5 200 véhicules par collecte toutes les 120 s, 0 rejet ; structure réelle des API documentée | `docs/data.md`, `01-dashboard.png` |
| Tests automatisés ≥ 80 % | 124 tests, **couverture 98,83 %** (Jenkins, image `python:3.13-slim`) | `jenkins/jenkins-build-2-dev-succes.log` |
| SonarQube + Quality Gate | Quality Gate `EFREI-CICD` (couverture ≥ 80 %, duplication ≤ 3 %, notes A, hotspots revus, nouveau code ≥ 80 %) → **Passed** sur `dev` | logs Jenkins #2 et #3 (`Quality gate is 'OK'`) |
| Quality Gate bloquant | branche `test-quality-gate` (code dupliqué non testé) : tests OK (87,44 %) puis `Quality gate is 'ERROR'` → **pipeline interrompu**, aucune image publiée | `07-jenkins-quality-gate-failed.png`, log associé |
| Pipeline Jenkins complet | Checkout → Préparation → Tests → SonarQube → Quality Gate → Build ×3 → Push Docker Hub → Déploiement K3s → Vérification de `/api/health` : **builds #2, #3 et #6 SUCCESS** | `jenkins/` |
| Images Docker | 3 Dockerfiles multi-étapes, utilisateur non root ; tags `<BUILD>-<SHA8>` (`2-c6078b54`, `3-8b93d97e`, `6-f0f25d72`) + `latest` | `dockerhub-tags.md` |
| Déploiement Kubernetes distant | K3s sur VM Azure (4 vCPU, 16 Go) ; Kustomize ; Ingress Traefik ; Secret créé hors Git ; version servie = `6-f0f25d72` | `cluster-k3s-etat.md`, `03-api-health.png` |
| Rollback | `rollback.sh` : retour à `0-129034ba` vérifié par `/api/health`, puis redéploiement de `2-c6078b54` | `cluster-k3s-etat.md`, `docs/jenkins.md` §5 |
| Cassandra RF=3 | StatefulSet 3 nœuds, PVC 5 Gi chacun, keyspace `NetworkTopologyStrategy {'dc1': 3}`, 3 nœuds `UN` | `cluster-k3s-etat.md` |
| Tests ONE / QUORUM / ALL | 6 scénarios (sain, 1 nœud absent, retour du nœud + repair, 2 nœuds absents, lecture périmée) : **35/35 opérations conformes** | `cassandra/`, `docs/cassandra.md` |
| Supervision | 6 cibles Prometheus `UP`, 8 alertes chargées, dashboard Grafana ; panne d'un nœud → `DN`, alerte `firing`, application toujours `ok` | `14-…`, `15-…`, `16-…`, `monitoring/` |
| Secrets | aucun secret dans Git, les images ou les logs (contrôle `git grep` avant chaque push ; `.env` et `ci/.env` ignorés) | — |

## 3. Problèmes rencontrés en conditions réelles et corrections

| Problème constaté | Correction (commit sur `dev`) |
|---|---|
| Scripts en CRLF sous Windows (`$'\r'` sur le VPS) | `.gitattributes` force LF pour scripts, YAML et Jenkinsfile |
| `install_k3s.sh` : `kubectl wait` lancé avant l'enregistrement du nœud | attente du nœud avant `kubectl wait` |
| `kubectl` de `deploy` inopérant en SSH non interactif (Jenkins) | `export KUBECONFIG` en tête du `.bashrc` |
| Premier déploiement en `ImagePullBackOff` : la base Kustomize renommait les images, l'overlay de `deploy.sh` ne s'appliquait plus (pods en `:latest`) | nom et tag fixés uniquement par l'overlay généré |
| Alerte `CassandraNodeUnreachableFromApp` restée active après les tests de panne (ancienne IP d'un pod redémarré) | jauge par `host_id`, réinitialisée à chaque mise à jour + test unitaire |
| Jenkins/SonarQube trop lourds pour le poste (8 Go) ; Docker contourne `ufw` | CI sur le VPS, ports liés à `127.0.0.1`, accès par tunnel SSH, `pollSCM` |
| Quotas Azure for Students (régions et familles de VM) | VM `Standard_D4s_v4` en Spain Central |

## 4. Documentation (§7.1)

| Point demandé | Emplacement |
|---|---|
| Présentation, architecture, choix techniques, organisation du dépôt | `README.md`, `docs/architecture.md` |
| Installation et lancement, variables d'environnement | `README.md` (Démarrage rapide, Variables d'environnement) |
| Tests, couverture, Quality Gate | `docs/tests-qualite.md` |
| Étapes Jenkins et credentials (sans valeurs) | `docs/jenkins.md` |
| Docker Hub, manifests Kubernetes, déploiement et rollback | `docs/deploiement.md`, `k8s/` |
| Cassandra : keyspace, réplication, topologie, protocole et résultats | `docs/cassandra.md` |
| Monitoring Prometheus / Grafana | `docs/monitoring.md` |
| Plan de la vidéo | `docs/video.md` (plan) |

## 5. Code réutilisé

Starter kit fourni par le formateur (`Santoudllo/efrei-real-time-urban-mobility-starter`), complété et corrigé ; voir la section « Code réutilisé » du `README.md`.
