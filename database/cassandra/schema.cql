-- Schéma Cassandra : historisation des snapshots de la flotte Dott.
-- Exécutable tel quel :  cqlsh -f database/cassandra/schema.cql
-- Le pipeline applique ce même fichier au démarrage (data_pipeline/load_cassandra.py)
-- en remplaçant le facteur de réplication par CASSANDRA_REPLICATION_FACTOR
-- (3 sur Kubernetes, 1 en local avec docker compose).

-- RF = 3 dans le datacenter logique dc1 (CASSANDRA_DC des pods du StatefulSet).
CREATE KEYSPACE IF NOT EXISTS mobility
  WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3}
  AND durable_writes = true;

-- Requête cible : « état de toute la flotte pendant l'heure H ».
-- Clé de partition : snapshot_hour (1 partition par heure, taille bornée :
--   ~30 collectes x quelques milliers de véhicules).
-- Clés de clustering : snapshot_ts DESC puis bike_id (lecture du dernier snapshot en tête).
CREATE TABLE IF NOT EXISTS mobility.fleet_snapshots_by_hour (
    snapshot_hour  timestamp,
    snapshot_ts    timestamp,
    bike_id        text,
    vehicle_type   text,
    lat            double,
    lon            double,
    battery_pct    double,
    range_km       double,
    battery_level  text,
    is_disabled    boolean,
    is_reserved    boolean,
    status         text,
    last_reported  timestamp,
    PRIMARY KEY ((snapshot_hour), snapshot_ts, bike_id)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC, bike_id ASC)
  AND default_time_to_live = 2592000;

-- Requête cible : « historique d'un véhicule sur une journée ».
-- Clé de partition composite (bike_id, snapshot_date) pour éviter une partition
-- qui grossit indéfiniment ; clustering par snapshot_ts DESC.
CREATE TABLE IF NOT EXISTS mobility.vehicle_history_by_day (
    bike_id        text,
    snapshot_date  date,
    snapshot_ts    timestamp,
    lat            double,
    lon            double,
    battery_pct    double,
    range_km       double,
    status         text,
    PRIMARY KEY ((bike_id, snapshot_date), snapshot_ts)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC)
  AND default_time_to_live = 2592000;

-- Table dédiée aux tests de cohérence ONE / QUORUM / ALL (scripts/cassandra/).
CREATE TABLE IF NOT EXISTS mobility.consistency_checks (
    check_id    text PRIMARY KEY,
    value       text,
    written_at  timestamp,
    written_cl  text
);
