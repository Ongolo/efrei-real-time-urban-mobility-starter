#!/usr/bin/env bash
# Crée (ou met à jour) le Quality Gate « EFREI-CICD » et l'associe au projet.
# Usage : SONAR_HOST_URL=http://sonar:9000 SONAR_ADMIN_TOKEN=xxx ./ci/sonarqube/setup_quality_gate.sh
# Le token est lu dans l'environnement : il n'est jamais écrit dans le dépôt.
set -euo pipefail

: "${SONAR_HOST_URL:?Variable SONAR_HOST_URL requise}"
: "${SONAR_ADMIN_TOKEN:?Variable SONAR_ADMIN_TOKEN requise (token administrateur)}"
GATE_NAME="${GATE_NAME:-EFREI-CICD}"
PROJECT_KEY="${PROJECT_KEY:-efrei-real-time-urban-mobility}"

# --fail-with-body : en cas de refus (4xx), SonarQube explique la raison dans le corps de la réponse.
api() { curl -sS --fail-with-body -u "${SONAR_ADMIN_TOKEN}:" "$@"; }

if api "${SONAR_HOST_URL}/api/qualitygates/show?name=${GATE_NAME}" >/dev/null 2>&1; then
  echo "Quality Gate ${GATE_NAME} existant : suppression des conditions pour le reconfigurer."
  for id in $(api "${SONAR_HOST_URL}/api/qualitygates/show?name=${GATE_NAME}" \
      | python3 -c 'import json,sys; print(" ".join(c["id"] for c in json.load(sys.stdin).get("conditions", [])))'); do
    api -X POST "${SONAR_HOST_URL}/api/qualitygates/delete_condition" -d "id=${id}" >/dev/null
  done
else
  api -X POST "${SONAR_HOST_URL}/api/qualitygates/create" -d "name=${GATE_NAME}" >/dev/null
  echo "Quality Gate ${GATE_NAME} créé."
fi

add_condition() {  # métrique, opérateur (LT|GT), seuil
  api -X POST "${SONAR_HOST_URL}/api/qualitygates/create_condition" \
    -d "gateName=${GATE_NAME}" -d "metric=$1" -d "op=$2" -d "error=$3" >/dev/null
  echo "  condition : $1 $2 $3"
}

# Conditions sur le code global (« Overall Code ») : bloquantes pour le pipeline.
add_condition coverage               LT 80   # couverture < 80 %  => échec
add_condition duplicated_lines_density GT 3  # duplication > 3 %  => échec
add_condition reliability_rating     GT 1    # note fiabilité pire que A (bugs)
add_condition security_rating        GT 1    # note sécurité pire que A (vulnérabilités)
add_condition sqale_rating           GT 1    # note maintenabilité pire que A (code smells)
add_condition security_hotspots_reviewed LT 100
# Conditions sur le nouveau code.
add_condition new_coverage           LT 80
add_condition new_duplicated_lines_density GT 3

api -X POST "${SONAR_HOST_URL}/api/qualitygates/select" \
  -d "gateName=${GATE_NAME}" -d "projectKey=${PROJECT_KEY}" >/dev/null
echo "Quality Gate ${GATE_NAME} associé au projet ${PROJECT_KEY}."
