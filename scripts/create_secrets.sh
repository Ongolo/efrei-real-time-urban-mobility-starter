#!/usr/bin/env bash
# Crée/met à jour le Secret Kubernetes à partir de variables d'environnement (jamais de Git).
# Usage (sur le VPS) :
#   read -rsp "Mot de passe PostgreSQL : " POSTGRES_PASSWORD; export POSTGRES_PASSWORD; echo
#   read -rsp "Mot de passe Grafana : " GRAFANA_ADMIN_PASSWORD; export GRAFANA_ADMIN_PASSWORD; echo
#   ./scripts/create_secrets.sh
set -euo pipefail
K8S_NS="${K8S_NAMESPACE:-mobility}"
: "${POSTGRES_PASSWORD:?Variable POSTGRES_PASSWORD requise}"
: "${GRAFANA_ADMIN_PASSWORD:?Variable GRAFANA_ADMIN_PASSWORD requise}"

kubectl get namespace "$K8S_NS" >/dev/null 2>&1 || kubectl create namespace "$K8S_NS"
kubectl -n "$K8S_NS" create secret generic mobility-secrets \
  --from-literal=POSTGRES_USER="${POSTGRES_USER:-mobility}" \
  --from-literal=POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  --from-literal=GRAFANA_ADMIN_USER="${GRAFANA_ADMIN_USER:-admin}" \
  --from-literal=GRAFANA_ADMIN_PASSWORD="$GRAFANA_ADMIN_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -
echo "Secret mobility-secrets à jour dans le namespace $K8S_NS (valeurs non affichées)."
