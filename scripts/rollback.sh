#!/usr/bin/env bash
# Retour à une version précédente (exécuté sur le VPS).
#   ./scripts/rollback.sh                 -> révision précédente de chaque Deployment (kubectl rollout undo)
#   ./scripts/rollback.sh <IMAGE_TAG>     -> redéploie une version publiée précise (ex. 41-1a2b3c4d)
#   ./scripts/rollback.sh --history       -> affiche l'historique des révisions et des tags déployés
set -euo pipefail
K8S_NS="${K8S_NAMESPACE:-mobility}"
HISTORY="${DEPLOY_HISTORY_FILE:-$HOME/mobility-deploy-history.log}"
DEPLOYMENTS="backend pipeline frontend"

case "${1:-}" in
  --history)
    for d in $DEPLOYMENTS; do kubectl -n "$K8S_NS" rollout history "deployment/$d"; done
    echo "Tags déployés :"; cat "$HISTORY" 2>/dev/null || echo "(aucun)"
    ;;
  "")
    for d in $DEPLOYMENTS; do
      kubectl -n "$K8S_NS" rollout undo "deployment/$d"
      kubectl -n "$K8S_NS" rollout status "deployment/$d" --timeout=300s
    done
    kubectl -n "$K8S_NS" get deploy -o custom-columns=NAME:.metadata.name,IMAGE:.spec.template.spec.containers[0].image
    ;;
  *)
    exec "$(dirname "$0")/deploy.sh" "$1"
    ;;
esac
