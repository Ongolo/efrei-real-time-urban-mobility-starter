# Cassandra : réplication RF=3 et niveaux de cohérence

## Configuration

| Élément | Valeur | Où |
|---|---|---|
| Nœuds | 3 instances distinctes `cassandra-0`, `cassandra-1`, `cassandra-2` | `StatefulSet` (`k8s/base/cassandra/cassandra.yaml`) |
| Stockage | un PVC `data-cassandra-N` de 5 Gi par pod, conservé si le pod est recréé | `volumeClaimTemplates` |
| Découverte | service headless `cassandra` (`clusterIP: None`) : un nom DNS stable par pod | même fichier |
| Seed | `cassandra-0.cassandra.mobility.svc.cluster.local` | `CASSANDRA_SEEDS` |
| Topologie | snitch `GossipingPropertyFileSnitch`, datacenter `dc1`, rack `rack1` | variables `CASSANDRA_DC/RACK` |
| Keyspace | `mobility` : `NetworkTopologyStrategy`, `{'dc1': 3}` | `database/cassandra/schema.cql` (appliqué par le pipeline) |
| Écritures du pipeline | `LOCAL_QUORUM` | `CASSANDRA_WRITE_CONSISTENCY` |

Commandes de vérification de la topologie :

```bash
kubectl -n mobility get sts cassandra; kubectl -n mobility get pods,pvc -l app=cassandra -o wide
kubectl -n mobility exec cassandra-0 -- nodetool status mobility        # 3 lignes « UN », Owns = 100 % chacun
kubectl -n mobility exec cassandra-0 -- nodetool describecluster        # un seul schéma, snitch, DC
kubectl -n mobility exec cassandra-0 -- nodetool getendpoints mobility consistency_checks <clé>   # 3 adresses
kubectl -n mobility exec cassandra-0 -- cqlsh -e "DESCRIBE KEYSPACE mobility"
```

Avec 3 nœuds et RF=3, chaque nœud détient une copie de chaque partition (`Owns (effective)` = 100 %).

## RF et niveau de cohérence : la différence

- Le **facteur de réplication (RF)** est une propriété **du keyspace** : il fixe **combien de copies** de chaque donnée existent dans le cluster (ici 3). Il est décidé à la création du keyspace et s'applique à toutes les requêtes.
- Le **niveau de cohérence (CL)** est choisi **pour chaque requête** : il fixe **combien de réplicas doivent répondre** pour que la lecture ou l'écriture soit considérée comme réussie. Une écriture en `ONE` est quand même envoyée aux 3 réplicas ; le coordinateur répond simplement dès le premier acquittement.

| CL (RF=3) | Réplicas requis | Nœuds en panne tolérés |
|---|---|---|
| ONE | 1 | 2 |
| QUORUM | ⌊3/2⌋ + 1 = 2 | 1 |
| ALL | 3 | 0 |

**Règle de cohérence forte** : si R + W > RF, l'ensemble des réplicas lus recoupe forcément celui des réplicas écrits, et la lecture renvoie la dernière valeur. `QUORUM`/`QUORUM` : 2 + 2 = 4 > 3. `ONE`/`ONE` : 1 + 1 = 2 ≤ 3, une lecture peut donc renvoyer une valeur périmée.

Les niveaux de cohérence ne remplacent pas une stratégie applicative de gestion des conflits : Cassandra résout les écritures concurrentes par « la dernière écriture gagne » (horodatage), sans fusion. Dans ce projet, le pipeline est le seul écrivain (un pod, stratégie Recreate) et chaque snapshot a une clé unique (`snapshot_ts`) : il n'y a pas d'écritures concurrentes sur une même ligne.

## Protocole de test

Script : `scripts/cassandra/consistency_tests.sh` (à lancer sur le VPS). Il consigne, pour chaque opération, la commande `cqlsh` exécutée, le CL, l'état des nœuds (`UN`/`DN` vus par le coordinateur), le résultat attendu et le résultat obtenu, dans `cassandra-results/run-<date>.log` et un tableau `summary-<date>.md`.

```bash
./scripts/cassandra/consistency_tests.sh          # scénarios 0 à 5 (~20 à 30 min)
```

Méthodes de panne : `kubectl scale statefulset cassandra --replicas=2|1` arrête proprement le ou les nœuds de plus grand index (`nodetool drain` en preStop, PVC conservés) ; l'isolation du scénario 5 utilise `nodetool disablegossip`. Le script remet toujours le cluster à 3 nœuds à la fin (et en cas d'interruption).

## Scénarios et résultats attendus

| # | Situation | Opérations | ONE | QUORUM | ALL |
|---|---|---|---|---|---|
| 1 | Cluster sain, 3 UN | écriture puis lecture à chaque niveau | OK | OK | OK |
| 2 | 1 nœud arrêté (2 UN / 1 DN) | écritures et lectures | OK | OK | **Échec** `Unavailable` |
| 3 | Retour du nœud | `rollout status`, `nodetool status`, hints, `nodetool repair`, lecture ALL des clés écrites pendant la panne | — | — | OK, valeurs à jour |
| 4 | 2 nœuds arrêtés (1 UN / 2 DN) | écritures et lectures | OK | **Échec** | **Échec** |
| 5 | Cohérence | v1 en ALL ; cassandra-2 arrêté ; v2 en ONE ; cassandra-2 revient (hinted handoff désactivé) puis est isolé ; lecture ONE depuis cassandra-2 | renvoie **v1 (périmée)** | Échec pendant l'isolation ; après réintégration renvoie **v2** + read repair | v2 |
|   |  | écriture QUORUM puis lecture QUORUM | — | toujours la dernière valeur | — |

## Résultats obtenus

Exécution réelle du 07/12/2026 à 19:25 UTC sur le VPS (K3s, StatefulSet `cassandra` 3/3, image `cassandra:4.1`) : `./scripts/cassandra/consistency_tests.sh all`. Journal complet et tableau brut : [`docs/preuves/cassandra/`](preuves/cassandra/). **35 opérations, 35 conformes au résultat attendu.**

| Scénario | Commande | CL | État des nœuds | Résultat obtenu | Interprétation |
|---|---|---|---|---|---|
| 0 | `nodetool status mobility`, `getendpoints mobility consistency_checks s0-…` | – | UN=3 | keyspace `{'class': 'NetworkTopologyStrategy', 'dc1': '3'}`, 3 nœuds `UN` à 100 % « Owns (effective) », une seule version de schéma, la clé est sur 3 adresses | RF=3 : chaque donnée est sur les 3 nœuds |
| 1 | écritures puis lectures croisées (coordinateurs cassandra-0 / cassandra-1) | ONE, QUORUM, ALL | UN=3 DN=0 | 12/12 OK | cluster sain : tous les niveaux disponibles |
| 2 | `kubectl scale sts cassandra --replicas=2` puis écritures/lectures | ONE, QUORUM : OK ; ALL : échec | UN=2 DN=1 | ALL refusé : `Unavailable … Cannot achieve consistency level ALL … required_replicas: 3, alive_replicas: 2` | ONE et QUORUM restent disponibles (2 réplicas ≥ 2) ; ALL échoue sans rien écrire |
| 3 | `--replicas=3`, `nodetool listpendinghints`, `nodetool repair -full`, relecture | ALL | UN=3 DN=0 | cassandra-2 revient avec le même nom, le même PVC et le même Host ID (`e7970f45…`) ; plus aucun hint en attente ; `Repair completed successfully` ; lectures ALL des clés écrites pendant la panne : OK | le nœud est réintégré et à jour (hinted handoff puis repair) |
| 4 | `--replicas=1` puis écritures/lectures | ONE : OK ; QUORUM, ALL : échec | UN=1 DN=2 | `Cannot achieve consistency level QUORUM … required_replicas: 2, alive_replicas: 1` | limite de RF=3 : avec un seul réplica, seul ONE fonctionne ; le pipeline (LOCAL_QUORUM) passerait en `partial` |
| 5 | hinted handoff désactivé ; `v1` écrit en ALL, `v2` écrit en ONE avec cassandra-2 arrêté ; isolation de cassandra-2 (`nodetool disablegossip` sur 0 et 1) puis lectures | ONE, QUORUM, ALL | UN=1 puis UN=3 | lecture ONE sur cassandra-2 isolé : **`v1` (valeur périmée)** ; QUORUM isolé : échec ; après `enablegossip`, QUORUM puis ALL : **`v2`** ; écriture puis lecture QUORUM : `w1` | cohérence à terme visible avec R+W ≤ RF ; QUORUM renvoie la valeur la plus récente et répare la réplique (read repair) ; R+W > RF garantit de lire la dernière écriture |

## Interprétation (à confronter à vos résultats)

1. **Cluster sain** : tous les niveaux réussissent, car 3 réplicas répondent. ALL a la latence la plus élevée (on attend le plus lent des trois).
2. **Un nœud absent** : ONE et QUORUM restent disponibles (≥ 2 réplicas vivants). ALL échoue immédiatement avec `Unavailable` : le coordinateur sait, grâce au gossip, qu'il ne peut pas réunir 3 réplicas, et refuse la requête sans rien écrire. Pendant la panne, les coordinateurs stockent des *hints* pour le nœud absent. Le pipeline (LOCAL_QUORUM) continue d'historiser sans interruption.
3. **Retour du nœud** : le pod revient avec **le même nom et le même PVC** ; il repasse `UN`, reçoit les hints (hinted handoff) puis `nodetool repair` garantit la convergence complète. Une lecture ALL réussit et renvoie les valeurs écrites pendant la panne : le nœud est réintégré et à jour.
4. **Deux nœuds absents** : seul ONE fonctionne. QUORUM échoue (1 réplica < 2) : c'est la limite de disponibilité de RF=3. Dans cette situation, les écritures du pipeline en LOCAL_QUORUM échouent : la collecte passe en statut `partial` (PostgreSQL reste alimenté) et l'alerte `CassandraNodeNotReady` se déclenche dans Prometheus.
5. **Cohérence** : avec W=1 et R=1 (R + W ≤ RF), la lecture sur la réplique en retard renvoie l'ancienne valeur : c'est une **cohérence à terme**. Une lecture QUORUM après réintégration compare les réplicas, renvoie la valeur la plus récente (horodatage) et répare la réplique en retard (*read repair*). Avec W=QUORUM et R=QUORUM (2 + 2 > 3), la dernière valeur est toujours lue, même si un nœud est absent. Le choix du niveau est un compromis cohérence / disponibilité / latence (théorème CAP) fait requête par requête.
