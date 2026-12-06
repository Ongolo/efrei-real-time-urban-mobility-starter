"""Métriques Prometheus exposées par le pipeline (port PIPELINE_METRICS_PORT)."""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

RUNS = Counter(
    "mobility_pipeline_runs_total",
    "Nombre d'exécutions du pipeline par statut.",
    ["status"],
)
RUN_DURATION = Histogram(
    "mobility_pipeline_run_duration_seconds",
    "Durée d'une exécution complète du pipeline.",
    buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300),
)
LAST_SUCCESS = Gauge(
    "mobility_pipeline_last_success_timestamp_seconds",
    "Horodatage Unix de la dernière ingestion réussie (totale ou partielle).",
)
VEHICLES_INGESTED = Gauge(
    "mobility_pipeline_vehicles_ingested",
    "Nombre de véhicules valides lors de la dernière collecte.",
)
ROWS_REJECTED = Counter(
    "mobility_pipeline_rows_rejected_total",
    "Lignes rejetées par la validation, par motif.",
    ["reason"],
)
SOURCE_ERRORS = Counter(
    "mobility_pipeline_source_errors_total",
    "Erreurs d'appel aux sources externes.",
    ["source"],
)
STORAGE_ERRORS = Counter(
    "mobility_pipeline_storage_errors_total",
    "Erreurs d'écriture par système de stockage.",
    ["store"],
)
CASSANDRA_NODE_UP = Gauge(
    "mobility_cassandra_node_up",
    "État d'un nœud Cassandra vu par le driver du pipeline (1 = joignable).",
    ["host"],
)
