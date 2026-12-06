"""Configuration du pipeline ETL."""
from __future__ import annotations

from dataclasses import dataclass, field

from mobility_core.settings import env_float, env_int, env_list, env_str, postgres_url


@dataclass(frozen=True)
class PipelineSettings:
    postgres_url: str
    cassandra_enabled: bool
    cassandra_hosts: list[str] = field(default_factory=list)
    cassandra_port: int = 9042
    cassandra_keyspace: str = "mobility"
    cassandra_dc: str = "dc1"
    cassandra_replication_factor: int = 3
    cassandra_write_consistency: str = "LOCAL_QUORUM"
    cassandra_username: str = ""
    cassandra_password: str = ""
    interval_seconds: int = 120
    max_retries: int = 3
    retry_backoff_seconds: float = 2.0
    weather_latitude: float = 48.8566
    weather_longitude: float = 2.3522
    metrics_port: int = 9100

    @classmethod
    def from_env(cls) -> "PipelineSettings":
        return cls(
            postgres_url=postgres_url(),
            cassandra_enabled=env_str("CASSANDRA_ENABLED", "true").lower() in {"1", "true", "yes"},
            cassandra_hosts=env_list("CASSANDRA_HOSTS", "localhost"),
            cassandra_port=env_int("CASSANDRA_PORT", 9042),
            cassandra_keyspace=env_str("CASSANDRA_KEYSPACE", "mobility"),
            cassandra_dc=env_str("CASSANDRA_DC", "dc1"),
            cassandra_replication_factor=env_int("CASSANDRA_REPLICATION_FACTOR", 3),
            cassandra_write_consistency=env_str("CASSANDRA_WRITE_CONSISTENCY", "LOCAL_QUORUM").upper(),
            cassandra_username=env_str("CASSANDRA_USERNAME"),
            cassandra_password=env_str("CASSANDRA_PASSWORD"),
            interval_seconds=env_int("INGESTION_INTERVAL_SECONDS", 120),
            max_retries=env_int("INGESTION_MAX_RETRIES", 3),
            retry_backoff_seconds=env_float("INGESTION_RETRY_BACKOFF_SECONDS", 2.0),
            weather_latitude=env_float("WEATHER_LATITUDE", 48.8566),
            weather_longitude=env_float("WEATHER_LONGITUDE", 2.3522),
            metrics_port=env_int("PIPELINE_METRICS_PORT", 9100),
        )
