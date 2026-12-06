from datetime import datetime, timedelta, timezone

import pytest

from data_pipeline.config import PipelineSettings
from mobility_core import rules
from mobility_core import settings as s


@pytest.mark.parametrize(
    ("pct", "level"),
    [(0, "critical"), (19.9, "critical"), (20, "low"), (39.9, "low"), (40, "ok"), (100, "ok"),
     (None, "unknown"), (float("nan"), "unknown")],
)
def test_battery_level_thresholds(pct, level):
    assert rules.battery_level(pct) == level


def test_status_and_availability():
    assert rules.vehicle_status(True, True) == rules.STATUS_DISABLED
    assert rules.vehicle_status(False, True) == rules.STATUS_RESERVED
    assert rules.vehicle_status(False, False) == rules.STATUS_AVAILABLE
    assert rules.is_available(False, False)
    assert not rules.is_available(True, False)
    assert not rules.is_available(False, True)


def test_postgres_url_from_parts(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/word")
    monkeypatch.setenv("POSTGRES_HOST", "db")
    monkeypatch.setenv("POSTGRES_PORT", "5433")
    monkeypatch.setenv("POSTGRES_DB", "mob")
    assert s.postgres_url() == "postgresql+psycopg2://u:p%40ss%2Fword@db:5433/mob"


def test_postgres_url_explicit(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    assert s.postgres_url() == "sqlite://"


def test_env_parsers(monkeypatch):
    monkeypatch.setenv("X_INT", "12")
    monkeypatch.setenv("X_FLOAT", "1.5")
    monkeypatch.setenv("X_LIST", "a, b,,c")
    monkeypatch.setenv("X_EMPTY", " ")
    assert s.env_int("X_INT", 0) == 12
    assert s.env_int("X_EMPTY", 7) == 7
    assert s.env_float("X_FLOAT", 0) == 1.5
    assert s.env_float("X_MISSING", 2.5) == 2.5
    assert s.env_list("X_LIST", "") == ["a", "b", "c"]
    monkeypatch.setenv("X_BAD", "abc")
    with pytest.raises(ValueError):
        s.env_int("X_BAD", 0)
    with pytest.raises(ValueError):
        s.env_float("X_BAD", 0)


def test_as_utc():
    naive = datetime(2026, 1, 1, 12, 0)
    assert s.as_utc(naive) == datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    paris = datetime(2026, 1, 1, 13, 0, tzinfo=timezone(timedelta(hours=1)))
    assert s.as_utc(paris) == datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert s.as_utc(None) is None
    assert s.utc_now().tzinfo is not None


def test_pipeline_settings_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("CASSANDRA_HOSTS", "c0,c1,c2")
    monkeypatch.setenv("CASSANDRA_ENABLED", "false")
    monkeypatch.setenv("CASSANDRA_WRITE_CONSISTENCY", "quorum")
    monkeypatch.setenv("INGESTION_INTERVAL_SECONDS", "30")
    cfg = PipelineSettings.from_env()
    assert cfg.cassandra_hosts == ["c0", "c1", "c2"]
    assert cfg.cassandra_enabled is False
    assert cfg.cassandra_write_consistency == "QUORUM"
    assert cfg.interval_seconds == 30
    assert cfg.cassandra_replication_factor == 3
