import threading

import pytest
from sqlalchemy import select

from data_pipeline import run
from data_pipeline.config import PipelineSettings
from data_pipeline.extract import ExtractionError
from data_pipeline.load_postgres import PostgresLoader
from mobility_core.db_schema import fleet_kpi_history, ingestion_runs, vehicles_current, weather_observations


@pytest.fixture
def settings():
    return PipelineSettings(postgres_url="sqlite://", cassandra_enabled=False, max_retries=1,
                            retry_backoff_seconds=0, interval_seconds=0)


class FakeCassandra:
    def __init__(self, fail=False):
        self.fail, self.written = fail, []

    def write_snapshot(self, records, snapshot_ts):
        if self.fail:
            raise RuntimeError("Unavailable")
        self.written.append(len(records))
        return len(records)


def rows(engine, table):
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(table))]


def fail(message="down"):
    def _raise():
        raise ExtractionError(message)
    return _raise


def test_run_once_success(engine, settings, raw_vehicles, weather_payload):
    cassandra = FakeCassandra()
    result = run.run_once(settings, PostgresLoader(engine), cassandra,
                          lambda: raw_vehicles, lambda: weather_payload)
    assert result.status == "success"
    assert result.vehicles_kept == 5
    assert cassandra.written == [5]
    assert len(rows(engine, vehicles_current)) == 5
    assert len(rows(engine, fleet_kpi_history)) == 1
    assert len(rows(engine, weather_observations)) == 1
    assert rows(engine, ingestion_runs)[0]["status"] == "success"


def test_run_once_vehicle_source_down_keeps_previous_state(engine, settings, raw_vehicles, weather_payload):
    loader = PostgresLoader(engine)
    run.run_once(settings, loader, FakeCassandra(), lambda: raw_vehicles, lambda: weather_payload)
    result = run.run_once(settings, loader, FakeCassandra(), fail("dott down"), lambda: weather_payload)
    assert result.status == "failed"
    assert len(rows(engine, vehicles_current)) == 5  # état précédent conservé
    runs = rows(engine, ingestion_runs)
    assert runs[-1]["status"] == "failed" and "dott down" in runs[-1]["error"]


def test_run_once_weather_down_is_partial(engine, settings, raw_vehicles):
    result = run.run_once(settings, PostgresLoader(engine), FakeCassandra(), lambda: raw_vehicles, fail())
    assert result.status == "partial"
    assert len(rows(engine, vehicles_current)) == 5
    assert rows(engine, weather_observations) == []


def test_run_once_cassandra_down_is_partial(engine, settings, raw_vehicles, weather_payload):
    result = run.run_once(settings, PostgresLoader(engine), FakeCassandra(fail=True),
                          lambda: raw_vehicles, lambda: weather_payload)
    assert result.status == "partial"
    assert any("cassandra" in e for e in result.errors)
    no_cluster = run.run_once(settings, PostgresLoader(engine), None, lambda: raw_vehicles, lambda: weather_payload)
    assert no_cluster.status == "partial"


def test_run_once_postgres_down_is_failed(settings, raw_vehicles, weather_payload):
    class BrokenPostgres:
        def replace_current_vehicles(self, records):
            raise RuntimeError("connection refused")

        def record_run(self, run_data):
            raise RuntimeError("connection refused")

    result = run.run_once(settings, BrokenPostgres(), FakeCassandra(), lambda: raw_vehicles,
                          lambda: weather_payload)
    assert result.status == "failed"


def test_run_once_default_extractors(monkeypatch, engine, settings, raw_vehicles, weather_payload):
    monkeypatch.setattr(run, "extract_vehicles", lambda retries, backoff: raw_vehicles)
    monkeypatch.setattr(run, "extract_weather", lambda lat, lon, retries, backoff: weather_payload)
    assert run.run_once(settings, PostgresLoader(engine), FakeCassandra()).status == "success"


def test_connect_cassandra_disabled_and_failure(monkeypatch, settings):
    assert run.connect_cassandra(settings) is None
    enabled = PipelineSettings(postgres_url="sqlite://", cassandra_enabled=True)

    def boom(_):
        raise ConnectionError("no host")

    monkeypatch.setattr("data_pipeline.load_cassandra.connect", boom)
    assert run.connect_cassandra(enabled) is None


def test_run_forever_iterations(monkeypatch, tmp_path, raw_vehicles, weather_payload):
    db_url = f"sqlite:///{tmp_path / 'pipeline.db'}"
    cfg = PipelineSettings(postgres_url=db_url, cassandra_enabled=True, interval_seconds=0)

    class Cluster(FakeCassandra):
        def update_node_metrics(self):
            raise RuntimeError("metadata indisponible")

    monkeypatch.setattr(run, "connect_cassandra", lambda _: Cluster())
    monkeypatch.setattr(run, "extract_vehicles", lambda retries, backoff: raw_vehicles)
    monkeypatch.setattr(run, "extract_weather", lambda lat, lon, retries, backoff: weather_payload)
    assert run.run_forever(cfg, threading.Event(), iterations=2) == 2
    stopped = threading.Event()
    stopped.set()
    assert run.run_forever(cfg, stopped) == 0


def test_main_once(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'main.db'}")
    monkeypatch.setenv("CASSANDRA_ENABLED", "false")
    seen = {}

    def fake_forever(cfg, stop, iterations=None):
        seen["iterations"] = iterations
        return 1

    monkeypatch.setattr(run, "run_forever", fake_forever)
    assert run.main(["--once"]) == 0
    assert seen["iterations"] == 1


def test_main_loop_starts_metrics_server(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'main.db'}")
    ports = []
    monkeypatch.setattr("prometheus_client.start_http_server", ports.append)
    monkeypatch.setattr(run, "run_forever", lambda cfg, stop, iterations=None: 0)
    assert run.main([]) == 0
    assert ports == [9100]
