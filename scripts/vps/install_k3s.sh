#!/usr/bin/env bash
# Préparation d'un VPS Ubuntu 22.04/24.04 : K3s (Kubernetes léger), utilisateur de déploiement, pare-feu.
# À exécuter une fois, en root :  sudo DEPLOY_USER=deploy DEPLOY_PUBKEY="ssh-ed25519 AAAA..." bash install_k3s.sh
# Ressources conseillées : 4 vCPU, 8 Go de RAM (3 nœuds Cassandra + Postgres + appli + monitoring), 40 Go disque.
set -euo pipefail
DEPLOY_USER="${DEPLOY_USER:-deploy}"

apt-get update && apt-get install -y curl ufw

# 1. K3s : Kubernetes certifié CNCF avec Traefik (Ingress) et local-path (StorageClass) intégrés.
curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="--write-kubeconfig-mode 600" sh -
# Juste après le démarrage, le nœud n'est pas encore enregistré : « kubectl wait » échouerait
# avec « no matching resources found ». On attend qu'il apparaisse (2 min max).
for _ in $(seq 1 60); do
  kubectl get node -o name 2>/dev/null | grep -q . && break
  sleep 2
done
kubectl wait --for=condition=Ready node --all --timeout=180s

# 2. Utilisateur de déploiement utilisé par Jenkins (clé SSH, kubeconfig personnel, pas de sudo).
id "$DEPLOY_USER" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$DEPLOY_USER"
install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh" "/home/$DEPLOY_USER/.kube"
if [ -n "${DEPLOY_PUBKEY:-}" ]; then
  echo "$DEPLOY_PUBKEY" >> "/home/$DEPLOY_USER/.ssh/authorized_keys"
  chown "$DEPLOY_USER:$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh/authorized_keys"
  chmod 600 "/home/$DEPLOY_USER/.ssh/authorized_keys"
fi
install -m 600 -o "$DEPLOY_USER" -g "$DEPLOY_USER" /etc/rancher/k3s/k3s.yaml "/home/$DEPLOY_USER/.kube/config"
# En tête du .bashrc : celui d'Ubuntu s'arrête tôt en mode non interactif (ssh deploy@vps "cmd",
# utilisé par Jenkins), un export ajouté en fin de fichier ne serait jamais lu.
grep -q KUBECONFIG "/home/$DEPLOY_USER/.bashrc" || sed -i '1i export KUBECONFIG=$HOME/.kube/config' "/home/$DEPLOY_USER/.bashrc"

# 3. Pare-feu : SSH + HTTP(S) uniquement. L'API Kubernetes (6443) n'est pas exposée.
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

kubectl get nodes -o wide
kubectl get storageclass
echo "K3s prêt. Créez ensuite le Secret : sudo -iu $DEPLOY_USER ./mobility-deploy/scripts/create_secrets.sh"
