# État du cluster K3s — 2026-12-07T21:28Z

$ kubectl get nodes -o wide
NAME           STATUS   ROLES           AGE    VERSION        INTERNAL-IP   EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION             CONTAINER-RUNTIME
vps-mobility   Ready    control-plane   3h9m   v1.37.3+k3s1   10.0.0.4      <none>        Ubuntu 24.04.5 LTS   7.0.0-1020-azure (amd64)   containerd://2.3.7-k3s1

$ kubectl -n mobility get deploy,sts,pods,svc,pvc,ingress
NAME                                 READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/backend              2/2     2            2           162m
deployment.apps/frontend             1/1     1            1           162m
deployment.apps/grafana              1/1     1            1           162m
deployment.apps/kube-state-metrics   1/1     1            1           162m
deployment.apps/pipeline             1/1     1            1           162m
deployment.apps/prometheus           1/1     1            1           162m

NAME                         READY   AGE
statefulset.apps/cassandra   3/3     162m
statefulset.apps/postgres    1/1     162m

NAME                                      READY   STATUS    RESTARTS   AGE
pod/backend-5dbc6cbf56-96w5t              1/1     Running   0          17m
pod/backend-5dbc6cbf56-df2dp              1/1     Running   0          17m
pod/cassandra-0                           1/1     Running   0          162m
pod/cassandra-1                           1/1     Running   0          118m
pod/cassandra-2                           1/1     Running   0          7m39s
pod/frontend-758b65c8c6-7wdhw             1/1     Running   0          17m
pod/grafana-77866d8c85-kx7l6              1/1     Running   0          162m
pod/kube-state-metrics-744dc94c97-p6pf8   1/1     Running   0          162m
pod/pipeline-fbb6bcb9d-98b4s              1/1     Running   0          17m
pod/postgres-0                            1/1     Running   0          162m
pod/prometheus-66d7f9fdf6-n2pqx           1/1     Running   0          162m

NAME                         TYPE        CLUSTER-IP     EXTERNAL-IP   PORT(S)                      AGE
service/backend              ClusterIP   10.43.135.3    <none>        8000/TCP                     162m
service/cassandra            ClusterIP   None           <none>        9042/TCP,7000/TCP,7199/TCP   162m
service/frontend             ClusterIP   10.43.58.113   <none>        8501/TCP                     162m
service/grafana              ClusterIP   10.43.85.65    <none>        3000/TCP                     162m
service/kube-state-metrics   ClusterIP   10.43.45.142   <none>        8080/TCP                     162m
service/pipeline-metrics     ClusterIP   10.43.226.39   <none>        9100/TCP                     162m
service/postgres             ClusterIP   10.43.151.90   <none>        5432/TCP                     162m
service/prometheus           ClusterIP   10.43.28.85    <none>        9090/TCP                     162m

NAME                                     STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
persistentvolumeclaim/data-cassandra-0   Bound    pvc-93c7a91e-2c03-4d24-aaf4-1cbe3c9b6917   5Gi        RWO            local-path     <unset>                 162m
persistentvolumeclaim/data-cassandra-1   Bound    pvc-f1042184-eb02-4d7d-bf00-063f788fdc26   5Gi        RWO            local-path     <unset>                 160m
persistentvolumeclaim/data-cassandra-2   Bound    pvc-e9f4f94e-464c-4f68-92a9-b4e15d297cbf   5Gi        RWO            local-path     <unset>                 159m
persistentvolumeclaim/data-postgres-0    Bound    pvc-d2906a87-43aa-4f0e-bb58-512cac30a099   2Gi        RWO            local-path     <unset>                 162m
persistentvolumeclaim/grafana-data       Bound    pvc-40731dba-754f-422c-b461-656f1f049f04   1Gi        RWO            local-path     <unset>                 162m
persistentvolumeclaim/prometheus-data    Bound    pvc-a237907f-ae6c-4e84-acfa-2330ba1f5952   5Gi        RWO            local-path     <unset>                 162m

NAME                                 CLASS     HOSTS   ADDRESS    PORTS   AGE
ingress.networking.k8s.io/mobility   traefik   *       10.0.0.4   80      162m

$ kubectl -n mobility exec cassandra-0 -- nodetool status mobility
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load       Tokens  Owns (effective)  Host ID                               Rack 
UN  10.42.0.51  33.22 MiB  16      100.0%            e7970f45-882a-489e-b521-8d3b15c06d02  rack1
UN  10.42.0.32  32.25 MiB  16      100.0%            e593eb33-9cd2-4bbd-a2d0-90ad3abe19c2  rack1
UN  10.42.0.19  32.24 MiB  16      100.0%            f9cfa1ab-f679-42fc-8ef3-f63af07739d6  rack1


$ kubectl -n mobility exec cassandra-0 -- cqlsh -e "DESCRIBE KEYSPACE mobility" | head -3
CREATE KEYSPACE mobility WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': '3'}  AND durable_writes = true;

$ ./scripts/rollback.sh --history
deployment.apps/backend 
REVISION  CHANGE-CAUSE
1         image yannickongolo/mobility-backend:0-129034ba
4         image yannickongolo/mobility-backend:0-129034ba
5         image yannickongolo/mobility-backend:2-c6078b54
6         image yannickongolo/mobility-backend:3-8b93d97e

deployment.apps/pipeline 
REVISION  CHANGE-CAUSE
1         image yannickongolo/mobility-pipeline:0-129034ba
4         image yannickongolo/mobility-pipeline:0-129034ba
5         image yannickongolo/mobility-pipeline:2-c6078b54
6         image yannickongolo/mobility-pipeline:3-8b93d97e

deployment.apps/frontend 
REVISION  CHANGE-CAUSE
1         image yannickongolo/mobility-frontend:0-129034ba
4         image yannickongolo/mobility-frontend:0-129034ba
5         image yannickongolo/mobility-frontend:2-c6078b54
6         image yannickongolo/mobility-frontend:3-8b93d97e

Tags déployés :
2026-12-07T18:57:29Z 0-129034ba
2026-12-07T21:01:00Z 2-c6078b54
2026-12-07T21:03:16Z 2-c6078b54
2026-12-07T21:11:28Z 3-8b93d97e

$ curl http://158.158.54.156/api/health
{"status":"ok","version":"3-8b93d97e","database":"ok","cassandra":"ok","last_successful_ingestion":"2026-12-07T21:26:24.100000Z"}