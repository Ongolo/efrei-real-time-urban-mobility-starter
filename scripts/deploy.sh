#!/usr/bin/env bash
# Déploie une version publiée sur Docker Hub dans le cluster Kubernetes (exécuté sur le VPS).
# Usage : DOCKERHUB_NAMESPACE=<compte> ./scripts/deploy.sh <IMAGE_TAG>
# Appelé par l'étape « Déploiement Kubernetes » du Jenkinsfile.
set -euo pipefail

TAG="${1:?Usage : deploy.sh <IMAGE_TAG>}"
NS_HUB="${DOCKERHUB_NAMESPACE:?Variable DOCKERHUB_NAMESPACE requise}"
K8S_NS="${K8S_NAMESPACE:-mobility}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OVERLAY="$ROOT/k8s/overlays/generated-$TAG"
HISTORY="${DEPLOY_HISTORY_FILE:-$HOME/mobility-deploy-history.log}"

echo "==> Déploiement de la version $TAG (images docker.io/$NS_HUB/*)"

if ! kubectl get namespace "$K8S_NS" >/dev/null 2>&1; then
  kubectl create namespace "$K8S_NS"
fi
if ! kubectl -n "$K8S_NS" get secret mobility-secrets >/dev/null 2>&1; then
  echo "ERREUR : le Secret mobility-secrets est absent. Lancer scripts/create_secrets.sh sur le VPS." >&2
  exit 1
fi

# Overlay généré : fixe le nom complet et le tag de chaque image (traçabilité commit -> pod).
mkdir -p "$OVERLAY"
cat > "$OVERLAY/kustomization.yaml" <<YAML
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../base
images:
  - { name: mobility-backend,  newName: docker.io/$NS_HUB/mobility-backend,  newTag: "$TAG" }
  - { name: mobility-pipeline, newName: docker.io/$NS_HUB/mobility-pipeline, newTag: "$TAG" }
  - { name: mobility-frontend, newName: docker.io/$NS_HUB/mobility-frontend, newTag: "$TAG" }
YAML

kubectl kustomize --load-restrictor LoadRestrictionsNone "$OVERLAY" > "$OVERLAY/rendered.yaml"
kubectl apply -f "$OVERLAY/rendered.yaml"

for deploy in backend pipeline frontend; do
  kubectl -n "$K8S_NS" annotate deployment "$deploy" --overwrite \
    kubernetes.io/change-cause="image $NS_HUB/mobility-$deploy:$TAG" >/dev/null
done

echo "==> Attente des workloads"
kubectl -n "$K8S_NS" rollout status statefulset/postgres --timeout=300s
# Premier déploiement : les 3 nœuds Cassandra démarrent l'un après l'autre (plusieurs minutes).
kubectl -n "$K8S_NS" rollout status statefulset/cassandra --timeout=1200s

FAILED=0
for deploy in backend pipeline frontend; do
  if ! kubectl -n "$K8S_NS" rollout status "deployment/$deploy" --timeout=300s; then
    echo "ÉCHEC du rollout de $deploy : retour automatique à la révision précédente." >&2
    kubectl -n "$K8S_NS" rollout undo "deployment/$deploy" || true
    FAILED=1
  fi
done
for deploy in prometheus kube-state-metrics grafana; do
  kubectl -n "$K8S_NS" rollout status "deployment/$deploy" --timeout=300s || FAILED=1
done

if [ "$FAILED" -ne 0 ]; then
  echo "Déploiement de $TAG en échec (rollback effectué pour les composants applicatifs)." >&2
  exit 1
fi

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $TAG" >> "$HISTORY"
# Conserver uniquement les 5 derniers overlays générés.
ls -1dt "$ROOT"/k8s/overlays/generated-* 2>/dev/null | tail -n +6 | xargs -r rm -rf

echo "==> Version $TAG déployée"
kubectl -n "$K8S_NS" get pods -o wide
