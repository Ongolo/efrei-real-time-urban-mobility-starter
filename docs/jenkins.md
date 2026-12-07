# Jenkins : intégration et déploiement continus

## 1. Mettre en place Jenkins et SonarQube (si non fournis)

Sur une machine avec Docker (VPS dédié à la CI conseillé : Jenkins + SonarQube demandent ~4 Go de RAM) :

```bash
export DOCKER_GID=$(getent group docker | cut -d: -f3)
sudo sysctl -w vm.max_map_count=524288          # requis par SonarQube
read -rsp "Mot de passe base Sonar : " P; echo "SONAR_DB_PASSWORD=$P" > ci/.env   # non versionné
docker compose -f ci/docker-compose.ci.yml --env-file ci/.env up -d --build
docker compose -f ci/docker-compose.ci.yml exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

L'image `ci/jenkins/Dockerfile` ajoute la CLI Docker et installe les plugins de `ci/jenkins/plugins.txt`.

## 2. Configurer SonarQube

1. Se connecter sur `http://<hôte>:9000` (admin/admin, mot de passe à changer).
2. *My Account → Security* : générer un token **administrateur** pour le script du Quality Gate, et un token de type *Global Analysis* pour Jenkins.
3. Créer le projet `efrei-real-time-urban-mobility`, puis le Quality Gate :
   ```bash
   SONAR_HOST_URL=http://<hôte>:9000 SONAR_ADMIN_TOKEN=<token admin> ./ci/sonarqube/setup_quality_gate.sh
   ```
4. *Administration → Configuration → Webhooks* : ajouter `http://jenkins:8080/sonarqube-webhook/` (ou l'URL publique de Jenkins). Ce webhook permet à `waitForQualityGate` de recevoir le statut.

## 3. Configurer Jenkins

**Administrer Jenkins → Outils** : *SonarQube Scanner installations* → nom `SonarScanner`, installation automatique.

**Administrer Jenkins → Système** : *SonarQube servers* → nom `SonarQube`, URL `http://sonarqube:9000`, token = credential *Secret text* `sonarqube-token`.

**Credentials** (aucune valeur n'apparaît dans le dépôt ni dans les logs) :

| ID | Type | Contenu |
|---|---|---|
| `dockerhub-credentials` | Username with password | identifiant Docker Hub + **Access Token** (Docker Hub → Account Settings → Personal access tokens, droits Read/Write) |
| `vps-ssh-key` | SSH Username with private key | utilisateur `deploy` + clé privée dont la clé publique est dans `~deploy/.ssh/authorized_keys` du VPS |
| `sonarqube-token` | Secret text | token d'analyse SonarQube |
| `github-token` (si dépôt privé) | Username with password | identifiant GitHub + Personal Access Token en lecture |

**Job** : *Nouveau item → Pipeline* nommé `urban-mobility`.
- *Build Triggers* : « GitHub hook trigger for GITScm polling ».
- *Pipeline* : « Pipeline script from SCM », Git, URL `https://github.com/<VOTRE_UTILISATEUR>/efrei-real-time-urban-mobility-starter.git`, branche `*/dev`, script `Jenkinsfile`.
- Au premier lancement, Jenkins enregistre les paramètres du Jenkinsfile : renseigner ensuite `DOCKERHUB_NAMESPACE`, `VPS_HOST`, `VPS_USER`, `APP_URL` (*Build with Parameters*), ou modifier leurs valeurs par défaut dans le Jenkinsfile.

**GitHub** : *Settings → Webhooks → Add webhook* sur votre fork, URL `http://<jenkins>:8080/github-webhook/`, type `application/json`, événement *push*. Si Jenkins n'est pas joignable depuis Internet, le `pollSCM` toutes les 5 minutes déclenche quand même le pipeline.

## 4. Étapes du pipeline

| Étape | Ce qui est fait | Échec si… |
|---|---|---|
| Checkout | `checkout scm` du fork, branche `dev` ; calcul du tag `BUILD_NUMBER-SHA8` | dépôt inaccessible |
| Préparation | conteneur `python:3.13-slim` (même base que les images), venv, `pip install -r requirements.txt` | dépendance introuvable |
| Tests | `pytest --cov` : `coverage.xml`, rapport HTML, `reports/junit.xml` publiés dans Jenkins | un test échoue ou couverture < 80 % |
| Analyse SonarQube | `sonar-scanner` avec version = tag et révision = commit | analyse impossible |
| Quality Gate | `waitForQualityGate abortPipeline: true` | statut ≠ Passed |
| Build Docker | 3 images construites en parallèle, labels OCI version/révision | build en erreur |
| Publication Docker Hub | `docker login --password-stdin`, push `:<tag>` (+ `:latest` sur dev/main) | push refusé |
| Déploiement Kubernetes | copie `k8s/ scripts/ monitoring/` sur le VPS par SSH, `scripts/deploy.sh <tag>` : apply + `rollout status` ; rollback automatique si un rollout échoue | rollout en échec |
| Vérification | `kubectl get deploy,sts,pods,svc,pvc,endpoints,ingress`, `nodetool status`, `GET /api/health` doit renvoyer `version = <tag>`, dashboard HTTP 200 | version différente ou service injoignable |

Les images locales sont supprimées et `docker logout` est exécuté à la fin de chaque build (bloc `post`).

## 5. Mise en place réelle (07/12/2026)

- Jenkins et SonarQube tournent **sur le VPS** (`docker compose -f ci/docker-compose.ci.yml`) : le poste de travail (8 Go de RAM) ne suffisait pas. Ils n'écoutent que sur `127.0.0.1` (Docker contourne `ufw` pour les ports publiés) ; accès par tunnel : `ssh -N -L 8080:localhost:8080 -L 9000:localhost:9000 <admin>@<IP_VPS>`.
- Jenkins n'étant pas joignable depuis Internet, le webhook GitHub n'est pas utilisé : le déclencheur est `pollSCM('H/5 * * * *')`.
- Job `urban-mobility` (branche `dev`) : build **#2 `2-c6078b54`** réussi de bout en bout — 124 tests, couverture 98,83 %, Quality Gate `EFREI-CICD` Passed, 3 images poussées, déploiement K3s, `/api/health` → `version: 2-c6078b54`.
- Job `urban-mobility-test-qg` (branche `test-quality-gate`, jamais fusionnée) : copie non testée de `transform.py` → duplication > 3 % et couverture du nouveau code < 80 % → build #1 : tests OK (125, couverture 87,44 % ≥ 80 %), puis `Quality gate is 'ERROR'` → **« Pipeline aborted due to quality gate failure »**, étapes Build / Publication / Déploiement sautées, aucune image publiée.
- Rollback testé : `./scripts/rollback.sh` (retour à `0-129034ba`, vérifié par `/api/health`), puis `./scripts/rollback.sh 2-c6078b54`.
