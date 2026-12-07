"""Chargement Cassandra : historisation des snapshots détaillés.

Chaque collecte écrit tous les véhicules dans deux tables dénormalisées
(une par requête cible, cf. database/cassandra/schema.cql). Les écritures sont
faites avec le niveau de cohérence CASSANDRA_WRITE_CONSISTENCY (LOCAL_QUORUM par
défaut : 2 réplicas sur 3 doivent acquitter, un nœud peut donc être absent).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from data_pipeline import metrics
from data_pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "database" / "cassandra" / "schema.cql"

INSERT_FLEET = """
INSERT INTO {ks}.fleet_snapshots_by_hour (
    snapshot_hour, snapshot_ts, bike_id, vehicle_type, lat, lon, battery_pct,
    range_km, battery_level, is_disabled, is_reserved, status, last_reported
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
INSERT_HISTORY = """
INSERT INTO {ks}.vehicle_history_by_day (
    bike_id, snapshot_date, snapshot_ts, lat, lon, battery_pct, range_km, status
) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""


def render_schema(cql: str, keyspace: str, dc: str, replication_factor: int) -> list[str]:
    """Adapte le schéma (keyspace, DC, RF) et le découpe en instructions."""
    text = "\n".join(line for line in cql.splitlines() if not line.strip().startswith("--"))
    text = re.sub(
        r"\{'class': 'NetworkTopologyStrategy', '[^']+': \d+\}",
        f"{{'class': 'NetworkTopologyStrategy', '{dc}': {replication_factor}}}",
        text,
    )
    text = re.sub(r"\bmobility\b", keyspace, text)
    return [stmt.strip() for stmt in text.split(";") if stmt.strip()]


def hour_bucket(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


class CassandraLoader:
    def __init__(self, session: Any, keyspace: str, consistency_level: Any = None) -> None:
        self.session = session
        self.keyspace = keyspace
        self.consistency_level = consistency_level
        self._prepared: dict[str, Any] = {}

    def ensure_schema(self, dc: str, replication_factor: int, schema_file: Path = SCHEMA_FILE) -> None:
        for statement in render_schema(schema_file.read_text(encoding="utf-8"), self.keyspace, dc, replication_factor):
            self.session.execute(statement)

    def _prepare(self, name: str, template: str) -> Any:
        if name not in self._prepared:
            prepared = self.session.prepare(template.format(ks=self.keyspace))
            if self.consistency_level is not None:
                prepared.consistency_level = self.consistency_level
            self._prepared[name] = prepared
        return self._prepared[name]

    def write_snapshot(self, records: list[dict[str, Any]], snapshot_ts: datetime, concurrency: int = 64) -> int:
        """Écrit un snapshot complet. Retourne le nombre de véhicules écrits."""
        from cassandra.concurrent import execute_concurrent_with_args

        if not records:
            return 0
        fleet_stmt = self._prepare("fleet", INSERT_FLEET)
        history_stmt = self._prepare("history", INSERT_HISTORY)
        bucket = hour_bucket(snapshot_ts)
        fleet_args = [
            (
                bucket, snapshot_ts, r["bike_id"], r["vehicle_type"], r["lat"], r["lon"],
                r["battery_pct"], r["range_km"], r["battery_level"], r["is_disabled"],
                r["is_reserved"], r["status"], r["last_reported"],
            )
            for r in records
        ]
        history_args = [
            (r["bike_id"], snapshot_ts.date(), snapshot_ts, r["lat"], r["lon"], r["battery_pct"], r["range_km"], r["status"])
            for r in records
        ]
        failures = 0
        for stmt, args in ((fleet_stmt, fleet_args), (history_stmt, history_args)):
            results = execute_concurrent_with_args(
                self.session, stmt, args, concurrency=concurrency, raise_on_first_error=False
            )
            failures += sum(1 for success, _ in results if not success)
        if failures:
            raise RuntimeError(f"{failures} écriture(s) Cassandra en échec sur {2 * len(records)}.")
        return len(records)

    def update_node_metrics(self) -> dict[str, bool]:
        """Publie l'état des nœuds connus du driver (gauge Prometheus).

        Sous Kubernetes, un pod Cassandra redémarré garde son identité (host_id) mais
        change d'IP : le driver peut conserver l'ancienne adresse, marquée « down ».
        On ne retient donc qu'une entrée par host_id (de préférence joignable) et on
        vide la jauge à chaque mise à jour, sinon l'alerte resterait active à tort.
        """
        states: dict[str, bool] = {}
        cluster = getattr(self.session, "cluster", None)
        if cluster is None:
            return states
        by_node: dict[str, tuple[str, bool]] = {}
        for host in cluster.metadata.all_hosts():
            address, up = str(host.address), bool(host.is_up)
            key = str(getattr(host, "host_id", None) or address)
            if key not in by_node or (up and not by_node[key][1]):
                by_node[key] = (address, up)
        metrics.CASSANDRA_NODE_UP.clear()
        for address, up in by_node.values():
            states[address] = up
            metrics.CASSANDRA_NODE_UP.labels(host=address).set(1 if up else 0)
        return states


def connect(settings: PipelineSettings) -> CassandraLoader:  # pragma: no cover - nécessite un cluster réel
    """Ouvre une session Cassandra (token-aware, DC-aware)."""
    from cassandra import ConsistencyLevel
    from cassandra.auth import PlainTextAuthProvider
    from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
    from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

    profile = ExecutionProfile(
        load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=settings.cassandra_dc)),
        request_timeout=20,
    )
    auth = None
    if settings.cassandra_username:
        auth = PlainTextAuthProvider(settings.cassandra_username, settings.cassandra_password)
    cluster = Cluster(
        contact_points=settings.cassandra_hosts,
        port=settings.cassandra_port,
        execution_profiles={EXEC_PROFILE_DEFAULT: profile},
        auth_provider=auth,
        protocol_version=5,
    )
    session = cluster.connect()
    level = getattr(ConsistencyLevel, settings.cassandra_write_consistency)
    loader = CassandraLoader(session, settings.cassandra_keyspace, consistency_level=level)
    loader.ensure_schema(settings.cassandra_dc, settings.cassandra_replication_factor)
    logger.info("Connecté à Cassandra %s (keyspace %s)", settings.cassandra_hosts, settings.cassandra_keyspace)
    return loader
