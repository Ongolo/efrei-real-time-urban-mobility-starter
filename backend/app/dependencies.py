"""Connexions aux bases (créées paresseusement, remplaçables dans les tests)."""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Iterator

from sqlalchemy import Connection, Engine, create_engine

from mobility_core.settings import env_list, env_int, env_str, postgres_url

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(postgres_url(), pool_pre_ping=True, pool_size=5, max_overflow=5)


def get_connection() -> Iterator[Connection]:
    with get_engine().connect() as conn:
        yield conn


HISTORY_QUERY = (
    "SELECT snapshot_ts, lat, lon, battery_pct, range_km, status FROM vehicle_history_by_day "
    "WHERE bike_id = %s AND snapshot_date = %s LIMIT %s"
)


class CassandraReader:
    """Lecture de l'historique détaillé d'un véhicule dans Cassandra.

    La session est ouverte directement sur le keyspace (``cluster.connect(keyspace)``) :
    les requêtes sont donc des chaînes constantes paramétrées.
    """

    def __init__(self, session: Any) -> None:
        self.session = session

    def vehicle_history(self, bike_id: str, day: Any, limit: int) -> list[dict[str, Any]]:
        rows = self.session.execute(HISTORY_QUERY, (bike_id, day, limit))
        return [row._asdict() if hasattr(row, "_asdict") else dict(row) for row in rows]

    def ping(self) -> None:
        self.session.execute("SELECT release_version FROM system.local")


_cassandra_reader: CassandraReader | None = None


def get_cassandra() -> CassandraReader | None:  # pragma: no cover - nécessite un cluster réel
    """Retourne un lecteur Cassandra, ou None si désactivé / injoignable."""
    global _cassandra_reader
    if env_str("CASSANDRA_ENABLED", "true").lower() not in {"1", "true", "yes"}:
        return None
    if _cassandra_reader is not None:
        return _cassandra_reader
    try:
        from cassandra import ConsistencyLevel
        from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
        from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

        level = getattr(ConsistencyLevel, env_str("CASSANDRA_READ_CONSISTENCY", "LOCAL_QUORUM").upper())
        profile = ExecutionProfile(
            load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=env_str("CASSANDRA_DC", "dc1"))),
            consistency_level=level,
            request_timeout=10,
        )
        cluster = Cluster(
            contact_points=env_list("CASSANDRA_HOSTS", "localhost"),
            port=env_int("CASSANDRA_PORT", 9042),
            execution_profiles={EXEC_PROFILE_DEFAULT: profile},
            protocol_version=5,
            connect_timeout=5,
        )
        _cassandra_reader = CassandraReader(cluster.connect(env_str("CASSANDRA_KEYSPACE", "mobility")))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cassandra injoignable : %s", exc)
        return None
    return _cassandra_reader
