# État dégradé — 2026-12-07T21:14:48Z — kubectl scale sts cassandra --replicas=2 (à 21:12:47Z)

## StatefulSet et pods Cassandra
NAME        READY   AGE
cassandra   2/2     148m
NAME                                  READY   STATUS    RESTARTS   AGE
cassandra-0                           1/1     Running   0          148m
cassandra-1                           1/1     Running   0          104m

## nodetool status (depuis cassandra-0)
UN  10.42.0.32  29.5 MiB   16      100.0%            e593eb33-9cd2-4bbd-a2d0-90ad3abe19c2  rack1
DN  10.42.0.34  29.45 MiB  16      100.0%            e7970f45-882a-489e-b521-8d3b15c06d02  rack1
UN  10.42.0.19  29.48 MiB  16      100.0%            f9cfa1ab-f679-42fc-8ef3-f63af07739d6  rack1

## Prometheus : cibles
- kube-state-metrics http://kube-state-metrics:8080/metrics up
- kubernetes-cadvisor https://kubernetes.default.svc:443/api/v1/nodes/vps-mobility/proxy/metrics/cadvisor up
- kubernetes-pods http://10.42.0.47:8000/metrics up
- kubernetes-pods http://10.42.0.49:9100/metrics up
- kubernetes-pods http://10.42.0.50:8000/metrics up
- prometheus http://localhost:9090/metrics up

## Prometheus : alertes
- CassandraNodeUnreachableFromApp firing pipeline-fbb6bcb9d-98b4s

## mobility_cassandra_node_up (vu par le driver du pipeline)
- 10.42.0.19 1
- 10.42.0.32 1
- 10.42.0.34 0
## /api/health
{"status":"ok","version":"3-8b93d97e","database":"ok","cassandra":"ok","last_successful_ingestion":"2026-12-07T21:13:22.414000Z"}
## Lecture

Le nœud arrêté apparaît `DN` dans l'anneau ; le driver du pipeline le voit injoignable (`mobility_cassandra_node_up = 0`) et l'alerte `CassandraNodeUnreachableFromApp` passe à `firing` après 1 min. Toutes les cibles Prometheus restent `UP` et `/api/health` reste `ok` : avec 2 réplicas sur 3, les écritures et lectures `LOCAL_QUORUM` continuent (cf. scénario 2 de `docs/cassandra.md`). `CassandraNodeNotReady` ne se déclenche pas ici, car `kubectl scale` supprime le pod au lieu de le rendre non prêt.
