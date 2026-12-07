from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from data_pipeline import load_cassandra as lc
from data_pipeline.load_postgres import PostgresLoader
from data_pipeline.transform import dataframe_to_records, transform_vehicles
from mobility_core.db_schema import ingestion_runs, vehicles_current
from tests.conftest import SNAPSHOT


def count(engine, table):
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


def test_replace_current_vehicles_is_full_replacement(engine, raw_vehicles):
    loader = PostgresLoader(engine)
    df, _ = transform_vehicles(raw_vehicles, SNAPSHOT)
    assert loader.replace_current_vehicles(dataframe_to_records(df)) == 5
    df2, _ = transform_vehicles(raw_vehicles[:2], SNAPSHOT + timedelta(minutes=2))
    loader.replace_current_vehicles(dataframe_to_records(df2))
    assert count(engine, vehicles_current) == 2
    loader.replace_current_vehicles([])
    assert count(engine, vehicles_current) == 0


def test_record_run(engine):
    PostgresLoader(engine).record_run({"snapshot_ts": SNAPSHOT, "status": "failed", "vehicles_raw": 0,
                                       "vehicles_kept": 0, "rejected": 0, "duration_seconds": 0.1,
                                       "error": "boom"})
    assert count(engine, ingestion_runs) == 1


def test_from_url_creates_engine():
    loader = PostgresLoader.from_url("sqlite://")
    loader.ensure_schema()
    assert count(loader.engine, vehicles_current) == 0


# --------------------------------------------------------------------- Cassandra
def test_render_schema_keeps_rf3_by_default():
    statements = lc.render_schema(lc.SCHEMA_FILE.read_text(), "mobility", "dc1", 3)
    assert "'dc1': 3" in statements[0]
    assert len(statements) == 4
    assert all("--" not in stmt for stmt in statements)


def test_render_schema_local_override():
    statements = lc.render_schema(lc.SCHEMA_FILE.read_text(), "mobility_dev", "datacenter1", 1)
    assert "'datacenter1': 1" in statements[0]
    assert "mobility_dev.fleet_snapshots_by_hour" in statements[1]


class FakeSession:
    def __init__(self, hosts=()):
        self.executed, self.prepared = [], []
        self.cluster = SimpleNamespace(metadata=SimpleNamespace(all_hosts=lambda: hosts))

    def execute(self, statement, params=None):
        self.executed.append(statement)

    def prepare(self, query):
        self.prepared.append(query)
        return SimpleNamespace(query=query, consistency_level=None)


def test_ensure_schema_executes_all_statements():
    session = FakeSession()
    lc.CassandraLoader(session, "mobility").ensure_schema("dc1", 3)
    assert len(session.executed) == 4


def test_write_snapshot_uses_both_tables(monkeypatch, raw_vehicles):
    calls = []

    def fake_concurrent(session, stmt, args, concurrency, raise_on_first_error):
        calls.append((stmt, list(args)))
        return [(True, None)] * len(args)

    monkeypatch.setattr("cassandra.concurrent.execute_concurrent_with_args", fake_concurrent)
    session = FakeSession()
    loader = lc.CassandraLoader(session, "mobility", consistency_level="QUORUM")
    df, _ = transform_vehicles(raw_vehicles, SNAPSHOT)
    assert loader.write_snapshot(dataframe_to_records(df), SNAPSHOT) == 5
    assert len(calls) == 2
    fleet_args = calls[0][1]
    assert fleet_args[0][0] == SNAPSHOT.replace(minute=0)  # bucket horaire
    assert calls[0][0].consistency_level == "QUORUM"
    assert calls[1][1][0][1] == SNAPSHOT.date()
    loader.write_snapshot(dataframe_to_records(df), SNAPSHOT)
    assert len(session.prepared) == 2  # requêtes préparées une seule fois
    assert loader.write_snapshot([], SNAPSHOT) == 0


def test_write_snapshot_reports_failures(monkeypatch, raw_vehicles):
    monkeypatch.setattr(
        "cassandra.concurrent.execute_concurrent_with_args",
        lambda session, stmt, args, concurrency, raise_on_first_error: [(False, Exception("x"))] * len(args),
    )
    df, _ = transform_vehicles(raw_vehicles, SNAPSHOT)
    with pytest.raises(RuntimeError, match="10 écriture"):
        lc.CassandraLoader(FakeSession(), "mobility").write_snapshot(dataframe_to_records(df), SNAPSHOT)


def test_update_node_metrics():
    hosts = [SimpleNamespace(address="10.0.0.1", is_up=True), SimpleNamespace(address="10.0.0.2", is_up=False)]
    states = lc.CassandraLoader(FakeSession(hosts), "mobility").update_node_metrics()
    assert states == {"10.0.0.1": True, "10.0.0.2": False}
    assert lc.CassandraLoader(SimpleNamespace(), "mobility").update_node_metrics() == {}


def test_update_node_metrics_ignores_stale_ip_of_restarted_node():
    # cassandra-2 redémarré : même host_id, nouvelle IP ; l'ancienne IP reste « down » dans le driver.
    hosts = [
        SimpleNamespace(address="10.42.0.26", is_up=False, host_id="id-2"),
        SimpleNamespace(address="10.42.0.34", is_up=True, host_id="id-2"),
        SimpleNamespace(address="10.42.0.19", is_up=True, host_id="id-0"),
    ]
    states = lc.CassandraLoader(FakeSession(hosts), "mobility").update_node_metrics()
    assert states == {"10.42.0.34": True, "10.42.0.19": True}
    published = {s.labels["host"] for m in lc.metrics.CASSANDRA_NODE_UP.collect() for s in m.samples}
    assert published == {"10.42.0.34", "10.42.0.19"}
