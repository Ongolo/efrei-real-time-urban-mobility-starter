#!/usr/bin/env bash
# Tests de réplication et de cohérence Cassandra (RF=3, 3 nœuds) — cahier des charges §5.8.
#
# À exécuter sur le VPS (kubectl configuré), dans un environnement de test maîtrisé :
#   ./scripts/cassandra/consistency_tests.sh            # scénarios 0 à 5
#   ./scripts/cassandra/consistency_tests.sh 2          # un seul scénario
#   (le scénario 3 relit les clés écrites au scénario 2 : lancez-les dans la même exécution
#    avec « all », ou fixez RUN_ID=<valeur> pour enchaîner « 2 » puis « 3 »)
#
# Pour chaque opération, le script consigne : la commande exécutée, le niveau de cohérence,
# l'état des nœuds (nodetool), le résultat obtenu et le résultat attendu.
# Sorties : cassandra-results/run-<date>.log (journal complet) et summary-<date>.md (tableau).
#
# Méthodes de panne :
#   - arrêt d'un ou deux nœuds : kubectl scale statefulset cassandra --replicas=2|1
#     (le StatefulSet supprime d'abord le plus grand index ; les PVC sont conservés) ;
#   - isolation (scénario 5) : nodetool disablegossip / enablegossip.
set -uo pipefail

NS="${K8S_NAMESPACE:-mobility}"
KS="${CASSANDRA_KEYSPACE:-mobility}"
TABLE="$KS.consistency_checks"
OUT_DIR="${OUT_DIR:-./cassandra-results}"
STAMP="$(date +%Y%m%d-%H%M%S)"
LOG="$OUT_DIR/run-$STAMP.log"
SUMMARY="$OUT_DIR/summary-$STAMP.md"
RUN_ID="${RUN_ID:-$STAMP}"
mkdir -p "$OUT_DIR"

log() { echo -e "$*" | tee -a "$LOG"; }
section() { log "\n================================================================"; log "$*"; log "================================================================"; }

k() { kubectl -n "$NS" "$@"; }

# Exécute une requête CQL depuis un pod (le nœud local est le coordinateur).
cql() {
  local pod="$1" stmt="$2"
  log "\$ kubectl -n $NS exec $pod -- cqlsh -e \"$stmt\""
  local out rc
  out="$(k exec "$pod" -- cqlsh -e "$stmt" 2>&1)"; rc=$?
  log "$out"
  if [ $rc -ne 0 ] || grep -qiE "Unavailable|NoHostAvailable|ReadTimeout|WriteTimeout|ReadFailure|WriteFailure|Error from server" <<<"$out"; then
    LAST_OUTPUT="$out"; return 1
  fi
  LAST_OUTPUT="$out"; return 0
}

nodes_state() {  # résumé « UN=x DN=y » vu depuis un pod
  local pod="${1:-cassandra-0}" status
  status="$(k exec "$pod" -- nodetool status "$KS" 2>/dev/null)"
  echo "UN=$(grep -cE '^UN' <<<"$status") DN=$(grep -cE '^DN' <<<"$status")"
}

record() {  # scénario | opération | CL | pod | attendu | obtenu | état
  local status="conforme"
  [ "$5" != "$6" ] && status="**NON conforme**"
  echo "| $1 | \`$2\` | $3 | $4 | $7 | $5 | $6 | $status |" >> "$SUMMARY"
}

attempt() {  # scénario, pod, CL, write|read, clé, valeur, attendu (OK|ÉCHEC)
  local scen="$1" pod="$2" cl="$3" op="$4" key="$5" value="$6" expected="$7" stmt result state
  state="$(nodes_state "$pod")"
  if [ "$op" = "write" ]; then
    stmt="CONSISTENCY $cl; INSERT INTO $TABLE (check_id, value, written_at, written_cl) VALUES ('$key', '$value', toTimestamp(now()), '$cl');"
  else
    stmt="CONSISTENCY $cl; SELECT check_id, value, written_cl FROM $TABLE WHERE check_id = '$key';"
  fi
  log "\n--- [$scen] $op CL=$cl depuis $pod | nœuds : $state | attendu : $expected"
  if cql "$pod" "$stmt"; then result="OK"; else result="ÉCHEC"; fi
  if [ "$op" = "read" ] && [ "$result" = "OK" ]; then
    local got; got="$(grep -oE "\| +[^|]+ +\| +[A-Z_]+ *$" <<<"$LAST_OUTPUT" | head -1 | awk -F'|' '{gsub(/ /,"",$2); print $2}')"
    log ">> valeur lue : ${got:-<aucune ligne>}"
    [ -n "$value" ] && [ "$got" != "$value" ] && result="OK (valeur lue : ${got:-aucune})"
  fi
  log ">> résultat : $result"
  record "$scen" "$op $key" "$cl" "$pod" "$expected" "$result" "$state"
}

wait_ring() {  # attend que le pod voie N nœuds UN
  local expected="$1" pod="${2:-cassandra-0}"
  for _ in $(seq 1 60); do
    [ "$(nodes_state "$pod")" = "UN=$expected DN=$((3 - expected))" ] && { log "Anneau vu depuis $pod : $(nodes_state "$pod")"; return 0; }
    sleep 5
  done
  log "ATTENTION : état attendu UN=$expected non atteint ($(nodes_state "$pod"))"; return 1
}

scale_to() {
  local replicas="$1"
  log "\$ kubectl -n $NS scale statefulset cassandra --replicas=$replicas"
  k scale statefulset cassandra --replicas="$replicas" | tee -a "$LOG"
  if [ "$replicas" -lt 3 ]; then
    for ordinal in $(seq "$replicas" 2); do
      k wait --for=delete "pod/cassandra-$ordinal" --timeout=300s >/dev/null 2>&1 || true
    done
  else
    k rollout status statefulset/cassandra --timeout=1200s | tee -a "$LOG"
  fi
  wait_ring "$replicas"
  k get pods -l app=cassandra -o wide | tee -a "$LOG"
}

expected_for() {  # niveau de cohérence, nombre de réplicas vivants -> OK | ÉCHEC
  local cl="$1" alive="$2" required
  case "$cl" in ONE) required=1 ;; QUORUM) required=2 ;; ALL) required=3 ;; esac
  [ "$alive" -ge "$required" ] && echo "OK" || echo "ÉCHEC"
}

# ------------------------------------------------------------------ scénarios
scenario_0() {
  section "Scénario 0 — Topologie, keyspace RF=3 et répartition des réplicas"
  k get statefulset cassandra -o wide | tee -a "$LOG"
  k get pods -l app=cassandra -o wide | tee -a "$LOG"
  k get pvc -l app=cassandra | tee -a "$LOG"
  wait_ring 3
  cql cassandra-0 "CREATE KEYSPACE IF NOT EXISTS $KS WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3};"
  cql cassandra-0 "CREATE TABLE IF NOT EXISTS $TABLE (check_id text PRIMARY KEY, value text, written_at timestamp, written_cl text);"
  cql cassandra-0 "SELECT keyspace_name, replication FROM system_schema.keyspaces WHERE keyspace_name = '$KS';"
  log "\$ kubectl exec cassandra-0 -- nodetool status $KS"
  k exec cassandra-0 -- nodetool status "$KS" | tee -a "$LOG"
  log "\$ kubectl exec cassandra-0 -- nodetool describecluster"
  k exec cassandra-0 -- nodetool describecluster | tee -a "$LOG"
  log "\$ kubectl exec cassandra-0 -- nodetool getendpoints $KS consistency_checks s0-$RUN_ID   (3 adresses attendues)"
  k exec cassandra-0 -- nodetool getendpoints "$KS" consistency_checks "s0-$RUN_ID" | tee -a "$LOG"
}

scenario_1() {
  section "Scénario 1 — Cluster sain (3/3) : écritures et lectures ONE / QUORUM / ALL"
  wait_ring 3
  for cl in ONE QUORUM ALL; do
    attempt S1 cassandra-0 "$cl" write "s1-$cl-$RUN_ID" "v-$cl" OK
  done
  for cl in ONE QUORUM ALL; do
    for written in ONE QUORUM ALL; do
      attempt S1 cassandra-1 "$cl" read "s1-$written-$RUN_ID" "v-$written" OK
    done
  done
}

scenario_2() {
  section "Scénario 2 — Un nœud indisponible (2/3)"
  scale_to 2
  for cl in ONE QUORUM ALL; do
    attempt S2 cassandra-0 "$cl" write "s2-$cl-$RUN_ID" "v-$cl" "$(expected_for "$cl" 2)"
  done
  for cl in ONE QUORUM ALL; do
    attempt S2 cassandra-0 "$cl" read "s2-ONE-$RUN_ID" "v-ONE" "$(expected_for "$cl" 2)"
  done
}

scenario_3() {
  section "Scénario 3 — Retour du nœud : réintégration et convergence"
  scale_to 3
  log "\$ kubectl exec cassandra-2 -- nodetool status $KS"
  k exec cassandra-2 -- nodetool status "$KS" | tee -a "$LOG"
  log "\$ kubectl exec cassandra-0 -- nodetool listpendinghints   (hints rejoués vers cassandra-2)"
  k exec cassandra-0 -- nodetool listpendinghints 2>&1 | tee -a "$LOG"
  log "\$ kubectl exec cassandra-2 -- nodetool repair -full $KS consistency_checks"
  k exec cassandra-2 -- nodetool repair -full "$KS" consistency_checks 2>&1 | tail -5 | tee -a "$LOG"
  # Les écritures faites pendant la panne doivent être lisibles en ALL (les 3 réplicas répondent).
  for cl in ONE QUORUM; do
    attempt S3 cassandra-2 ALL read "s2-$cl-$RUN_ID" "v-$cl" OK
  done
  attempt S3 cassandra-2 ALL write "s3-$RUN_ID" "v-back" OK
}

scenario_4() {
  section "Scénario 4 — Deux nœuds indisponibles (1/3)"
  scale_to 1
  for cl in ONE QUORUM ALL; do
    attempt S4 cassandra-0 "$cl" write "s4-$cl-$RUN_ID" "v-$cl" "$(expected_for "$cl" 1)"
  done
  for cl in ONE QUORUM ALL; do
    attempt S4 cassandra-0 "$cl" read "s4-ONE-$RUN_ID" "v-ONE" "$(expected_for "$cl" 1)"
  done
  scale_to 3
  log "\$ kubectl exec cassandra-0 -- nodetool repair -full $KS consistency_checks"
  k exec cassandra-0 -- nodetool repair -full "$KS" consistency_checks 2>&1 | tail -5 | tee -a "$LOG"
}

set_gossip() {  # enable|disable sur cassandra-0 et cassandra-1
  for pod in cassandra-0 cassandra-1; do
    log "\$ kubectl exec $pod -- nodetool ${1}gossip"
    k exec "$pod" -- nodetool "${1}gossip" 2>&1 | tee -a "$LOG"
  done
}

scenario_5() {
  section "Scénario 5 — Cohérence : lecture après écriture selon les niveaux"
  wait_ring 3
  local key="s5-$RUN_ID"
  log "Préparation : désactivation du hinted handoff pour rendre visible une réplique en retard."
  for pod in cassandra-0 cassandra-1 cassandra-2; do k exec "$pod" -- nodetool disablehandoff; done

  log "\n5a. Écriture v1 en ALL (les 3 réplicas ont v1)."
  attempt S5 cassandra-0 ALL write "$key" v1 OK
  log "\n5b. cassandra-2 arrêté, écriture v2 en ONE (seuls cassandra-0 et cassandra-1 reçoivent v2)."
  scale_to 2
  attempt S5 cassandra-0 ONE write "$key" v2 OK
  scale_to 3

  log "\n5c. Isolation de cassandra-2 (gossip coupé sur 0 et 1) puis lecture ONE depuis cassandra-2."
  set_gossip disable
  sleep 30
  log "État vu par cassandra-2 : $(nodes_state cassandra-2)"
  attempt S5 cassandra-2 ONE read "$key" v1 OK          # attendu : valeur périmée v1 (R + W = 1 + 1 <= RF)
  attempt S5 cassandra-2 QUORUM read "$key" v2 ÉCHEC    # un seul réplica joignable : QUORUM impossible
  set_gossip enable
  wait_ring 3 cassandra-2

  log "\n5d. Lecture QUORUM depuis cassandra-2 : la valeur la plus récente gagne (horodatage) + read repair."
  attempt S5 cassandra-2 QUORUM read "$key" v2 OK
  attempt S5 cassandra-2 ALL read "$key" v2 OK

  log "\n5e. Écriture QUORUM puis lecture QUORUM : R + W = 2 + 2 > RF = 3, lecture toujours à jour."
  attempt S5 cassandra-1 QUORUM write "$key-q" w1 OK
  attempt S5 cassandra-2 QUORUM read "$key-q" w1 OK

  for pod in cassandra-0 cassandra-1 cassandra-2; do k exec "$pod" -- nodetool enablehandoff; done
  log "Hinted handoff réactivé."
}

cleanup() {
  log "\nRemise en état : 3 réplicas, gossip et hinted handoff actifs."
  k scale statefulset cassandra --replicas=3 >/dev/null 2>&1
  for pod in cassandra-0 cassandra-1 cassandra-2; do
    k exec "$pod" -- nodetool enablegossip >/dev/null 2>&1
    k exec "$pod" -- nodetool enablehandoff >/dev/null 2>&1
  done
}
trap cleanup INT TERM

cat > "$SUMMARY" <<EOF
# Résultats des tests de cohérence Cassandra — $STAMP

Keyspace \`$KS\` (NetworkTopologyStrategy, dc1 = 3), table \`consistency_checks\`. Journal complet : \`$(basename "$LOG")\`.

| Scénario | Opération | CL | Coordinateur | État des nœuds | Attendu | Obtenu | Verdict |
|---|---|---|---|---|---|---|---|
EOF

TARGET="${1:-all}"
if [ "$TARGET" = "all" ]; then
  for s in 0 1 2 3 4 5; do "scenario_$s"; done
else
  "scenario_$TARGET"
fi

log "\nTerminé. Tableau : $SUMMARY"
cat "$SUMMARY"
