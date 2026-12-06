# Déploiement sur VPS avec Kubernetes (K3s)

## 1. Prérequis

- Un VPS Ubuntu 22.04/24.04 avec **4 vCPU, 8 Go de RAM, 40 Go de disque** au minimum (3 nœuds Cassandra à ~1,3 Go chacun + PostgreSQL + application + supervision). Exemples : Hetzner CPX31, OVH VPS Comfort, Scaleway DEV1-L/PRO2-S.
- Un accès SSH root (ou sudo) au VPS et une paire de clés SSH dédiée au déploiement.

## 2. Préparer le cluster (une fois)

```bash
scp scripts/vps/install_k3s.sh root@<IP_VPS>:
ssh root@<IP_VPS> 'DEPLOY_USER=deploy DEPLOY_PUBKEY="$(cat)" bash install_k3s.sh' < ~/.ssh/mobility_deploy.pub
```

Le script installe K3s (Kubernetes + Traefik + StorageClass `local-path`), crée l'utilisateur `deploy` avec son kubeconfig, et n'ouvre que les ports 22, 80 et 443 (l'API Kubernetes 6443 reste fermée).

Création du Secret, **sans passer par Git** :

```bash
ssh deploy@<IP_VPS>
git clone https://github.com/<VOTRE_UTILISATEUR>/efrei-real-time-urban-mobility-starter.git mobility-deploy   # ou laisser Jenkins copier les fichiers
cd mobility-deploy
read -rsp "Mot de passe PostgreSQL : " POSTGRES_PASSWORD; export POSTGRES_PASSWORD; echo
read -rsp "Mot de passe Grafana : " GRAFANA_ADMIN_PASSWORD; export GRAFANA_ADMIN_PASSWORD; echo
./scripts/create_secrets.sh
```

## 3. Déployer

**Automatiquement** : un `git push` sur `dev` déclenche Jenkins, qui exécute sur le VPS :

```bash
DOCKERHUB_NAMESPACE=<compte> ./scripts/deploy.sh <BUILD-SHA8>
```

**Manuellement** (même commande, pour une version déjà publiée sur Docker Hub).

`deploy.sh` :
1. vérifie la présence du Secret ;
2. génère `k8s/overlays/generated-<tag>/kustomization.yaml`, qui pointe les images `mobility-*` vers `docker.io/<compte>/mobility-*:<tag>` ;
3. rend les manifests (`kubectl kustomize --load-restrictor LoadRestrictionsNone`) et les applique ;
4. annote chaque Deployment (`kubernetes.io/change-cause`) pour un historique lisible ;
5. attend PostgreSQL, les 3 nœuds Cassandra (démarrage ordonné 0 → 1 → 2) et chaque Deployment ; **si un rollout échoue, il exécute `kubectl rollout undo`** et retourne une erreur (Jenkins passe alors en échec) ;
6. ajoute le tag dans `~/mobility-deploy-history.log`.

### Objets déployés (namespace `mobility`)

| Objet | Détail |
|---|---|
| `Deployment/backend` (2 réplicas) | RollingUpdate `maxUnavailable: 0`, readiness `/api/health/ready` (PostgreSQL joignable), liveness `/api/health/live`, requests/limits CPU-mémoire, `restartPolicy: Always`, utilisateur non root, système de fichiers en lecture seule |
| `Deployment/pipeline` (1 réplica) | stratégie Recreate (pas de double collecte), probes sur `/metrics` |
| `Deployment/frontend` | probes sur `/_stcore/health` |
| `StatefulSet/postgres` | PVC 2 Gi, probes `pg_isready` |
| `StatefulSet/cassandra` (3 réplicas) | service headless, PVC 5 Gi par pod, startup/readiness (`nodetool status` = UN)/liveness, `preStop: nodetool drain`, PodDisruptionBudget |
| `Service` | `backend`, `frontend`, `postgres`, `cassandra` (headless), `pipeline-metrics`, `prometheus`, `grafana`, `kube-state-metrics` |
| `Ingress/mobility` | `/` → dashboard, `/api`, `/docs`, `/redoc`, `/openapi.json` → API, `/grafana` → Grafana |
| `ConfigMap` | `mobility-config` (paramètres non sensibles) + configurations Prometheus/Grafana générées depuis `monitoring/` |
| `Secret/mobility-secrets` | créé par `create_secrets.sh`, modèle sans valeur dans `k8s/base/config/secret.example.yaml` |

## 4. Vérifier

```bash
kubectl -n mobility get deploy,statefulset,pods,svc,pvc,endpoints,ingress -o wide
kubectl -n mobility exec cassandra-0 -- nodetool status mobility
kubectl -n mobility logs deploy/pipeline --tail=20
curl -s http://<IP_VPS>/api/health      # {"status":"ok","version":"<tag>","database":"ok","cassandra":"ok",...}
```

URL de démonstration :

| Service | URL |
|---|---|
| Dashboard métier | `http://<IP_VPS>/` |
| API (Swagger) | `http://<IP_VPS>/docs` |
| Santé | `http://<IP_VPS>/api/health` |
| Grafana | `http://<IP_VPS>/grafana` (compte admin du Secret) |
| Prometheus | `kubectl -n mobility port-forward svc/prometheus 9090` puis `http://localhost:9090` |

Pour exposer en HTTPS avec un nom de domaine, ajouter un `host` et une section `tls` à l'Ingress (cert-manager + Let's Encrypt) ; ce n'est pas requis par le cahier des charges.

## 5. Mettre à jour et revenir en arrière

**Mise à jour** : pousser un commit sur `dev`. Le pipeline publie de nouvelles images `<BUILD>-<SHA>` et `deploy.sh` effectue un rolling update (les anciens pods restent servis tant que les nouveaux ne sont pas prêts).

**Retour à la version précédente** (sur le VPS) :

```bash
./scripts/rollback.sh --history            # révisions Kubernetes + tags déployés
./scripts/rollback.sh                      # kubectl rollout undo sur backend, pipeline, frontend
./scripts/rollback.sh 41-1a2b3c4d          # redéploie une version précise publiée sur Docker Hub
```

Depuis Jenkins, on peut aussi relancer un ancien build (*Replay*) : il redéploie exactement le tag de ce build.

Les images étant immuables et taguées par commit, chaque pod en production se relie à un commit : `kubectl -n mobility get deploy -o wide` affiche le tag, et `/api/health` renvoie la version.

## 6. Développement local (facultatif)

```bash
cp .env.example .env        # renseigner les mots de passe
docker compose up -d --build                 # API :8000, dashboard :8501, métriques pipeline :9100
docker compose --profile monitoring up -d    # Prometheus :9090, Grafana :3000
```

Le compose local utilise un seul nœud Cassandra (RF=1) ; la réplication RF=3 se démontre sur le cluster Kubernetes. Un lancement local ne valide pas l'exigence de déploiement distant.
