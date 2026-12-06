from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.app import dependencies
from data_pipeline.load_postgres import PostgresLoader
from tests.conftest import FakeCassandraReader


def test_live_and_ready(make_client):
    client = make_client()
    assert client.get("/api/health/live").json() == {"status": "alive"}
    assert client.get("/api/health/ready").json() == {"status": "ready"}


def test_health_ok_with_cassandra(make_client):
    body = make_client(cassandra=FakeCassandraReader()).get("/api/health").json()
    assert body["status"] == "ok"
    assert body["database"] == "ok" and body["cassandra"] == "ok"
    assert body["last_successful_ingestion"].startswith("2026-12-06T12:00:00")


def test_health_degraded_when_cassandra_down(make_client):
    body = make_client(cassandra=FakeCassandraReader(fail=True)).get("/api/health").json()
    assert body["status"] == "degraded" and body["cassandra"] == "unavailable"


def test_health_503_when_database_down(make_client):
    broken = create_engine("postgresql+psycopg2://u:p@127.0.0.1:1/db", connect_args={"connect_timeout": 1})
    response = make_client(engine=broken).get("/api/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"


def test_ready_503_when_database_down(make_client):
    broken = create_engine("postgresql+psycopg2://u:p@127.0.0.1:1/db", connect_args={"connect_timeout": 1})
    response = make_client(engine=broken).get("/api/health/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible."}


def test_vehicles_sorted_by_battery(make_client):
    body = make_client().get("/api/vehicles").json()
    assert body["total"] == 5
    assert [v["bike_id"] for v in body["items"]] == ["b-critical", "b-low", "b-disabled", "b-ok", "b-unknown"]


def test_vehicles_filters(make_client):
    client = make_client()
    assert client.get("/api/vehicles", params={"min_battery": 50}).json()["total"] == 2
    assert client.get("/api/vehicles", params={"max_battery": 40}).json()["total"] == 2
    assert client.get("/api/vehicles", params={"min_range_km": 30, "max_range_km": 50}).json()["total"] == 1
    assert client.get("/api/vehicles", params={"available": "true"}).json()["total"] == 3
    assert client.get("/api/vehicles", params={"available": "false"}).json()["total"] == 2
    assert client.get("/api/vehicles", params={"status": "reserved"}).json()["total"] == 1
    assert client.get("/api/vehicles", params={"vehicle_type": "dott_scooter"}).json()["total"] == 1
    assert client.get("/api/vehicles", params={"battery_level": "unknown"}).json()["total"] == 1
    page = client.get("/api/vehicles", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 5 and len(page["items"]) == 2


def test_vehicles_filter_validation(make_client):
    client = make_client()
    assert client.get("/api/vehicles", params={"min_battery": 80, "max_battery": 10}).status_code == 422
    assert client.get("/api/vehicles", params={"min_range_km": 9, "max_range_km": 1}).status_code == 422
    assert client.get("/api/vehicles", params={"status": "broken"}).status_code == 422
    assert client.get("/api/vehicles", params={"battery_level": "full"}).status_code == 422
    assert client.get("/api/vehicles", params={"min_battery": 150}).status_code == 422


def test_critical_use_case(make_client):
    body = make_client().get("/api/vehicles/critical").json()
    assert body["total"] == 1
    assert body["items"][0]["bike_id"] == "b-critical"
    assert body["items"][0]["battery_pct"] < 20


def test_vehicle_detail_and_404(make_client):
    client = make_client()
    detail = client.get("/api/vehicles/b-ok").json()
    assert detail["battery_pct"] == 80.0 and detail["range_km"] == 60.0 and detail["battery_level"] == "ok"
    assert client.get("/api/vehicles/nope").status_code == 404


def test_kpis(make_client):
    client = make_client()
    kpis = client.get("/api/kpis").json()
    assert kpis["total"] == 5 and kpis["available"] == 3 and kpis["critical"] == 1
    assert kpis["disabled"] == 1 and kpis["reserved"] == 1
    assert kpis["avg_battery_pct"] == 45.5 and kpis["avg_range_km"] == 33.5
    empty = client.get("/api/kpis", params={"vehicle_type": "aucun"}).json()
    assert empty["total"] == 0 and empty["avg_battery_pct"] is None


def test_distributions(make_client):
    client = make_client()
    battery = client.get("/api/stats/battery-distribution").json()
    assert battery["unit"] == "%" and len(battery["buckets"]) == 10
    assert sum(b["count"] for b in battery["buckets"]) == 4  # batterie inconnue exclue
    assert battery["buckets"][1] == {"start": 10.0, "end": 20.0, "count": 1}
    autonomy = client.get("/api/stats/range-distribution", params={"max_km": 50, "bin_size": 25}).json()
    assert autonomy["buckets"] == [
        {"start": 0.0, "end": 25.0, "count": 1},
        {"start": 25.0, "end": 50.0, "count": 2},
        {"start": 50.0, "end": None, "count": 1},
    ]
    assert client.get("/api/stats/status-distribution").json()["counts"] == {
        "available": 3, "disabled": 1, "reserved": 1}
    assert client.get("/api/stats/battery-levels").json()["counts"] == {
        "critical": 1, "low": 1, "ok": 2, "unknown": 1}
    assert client.get("/api/stats/vehicle-types").json()["counts"] == {"dott_bicycle": 4, "dott_scooter": 1}
    assert client.get("/api/vehicle-types").json() == ["dott_bicycle", "dott_scooter"]


def test_history(make_client):
    client = make_client()
    points = client.get("/api/stats/history").json()["points"]
    assert [p["total"] for p in points] == [3, 5]  # ordre chronologique
    recent = client.get("/api/stats/history", params={"start": "2026-12-06T11:59:00Z"}).json()["points"]
    assert len(recent) == 1
    old = client.get("/api/stats/history", params={"end": "2026-12-06T11:59:00+00:00"}).json()["points"]
    assert len(old) == 1
    bad = client.get("/api/stats/history", params={"start": "2026-12-07T00:00:00Z", "end": "2026-12-06T00:00:00Z"})
    assert bad.status_code == 422


def test_weather_and_ingestion(make_client):
    client = make_client()
    weather = client.get("/api/weather/latest").json()
    assert weather["temperature_c"] == 7.5 and weather["wind_speed_kmh"] == 12.4
    ingestion = client.get("/api/ingestion/latest").json()
    assert ingestion["status"] == "success" and ingestion["vehicles_kept"] == 5


def test_empty_database_returns_404(make_client):
    empty = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    PostgresLoader(empty).ensure_schema()
    client = make_client(engine=empty)
    assert client.get("/api/weather/latest").status_code == 404
    assert client.get("/api/ingestion/latest").status_code == 404
    assert client.get("/api/health").json()["last_successful_ingestion"] is None


def test_vehicle_history_from_cassandra(make_client):
    rows = [{"snapshot_ts": datetime(2026, 12, 6, 12, 0), "lat": 48.85, "lon": 2.35, "battery_pct": 50.0,
             "range_km": 30.0, "status": "available"}]
    client = make_client(cassandra=FakeCassandraReader(rows))
    body = client.get("/api/vehicles/b-ok/history", params={"day": "2026-12-06"}).json()
    assert body["date"] == "2026-12-06"
    assert body["points"][0]["snapshot_ts"].startswith("2026-12-06T12:00:00")
    assert client.get("/api/vehicles/b-ok/history").status_code == 200


def test_vehicle_history_unavailable(make_client):
    assert make_client(cassandra=None).get("/api/vehicles/b-ok/history").status_code == 503
    failing = make_client(cassandra=FakeCassandraReader(fail=True))
    assert failing.get("/api/vehicles/b-ok/history").status_code == 503


def test_metrics_endpoint(make_client):
    client = make_client()
    client.get("/api/kpis")
    client.get("/route-inconnue")
    text = client.get("/metrics").text
    assert 'mobility_api_http_requests_total{method="GET",route="/api/kpis",status="200"}' in text
    assert 'route="unmatched"' in text
    assert "mobility_api_http_request_duration_seconds_bucket" in text


def test_openapi_documented(make_client):
    spec = make_client().get("/openapi.json").json()
    assert "/api/health" in spec["paths"] and "/api/vehicles/critical" in spec["paths"]


class FakeRow:
    def __init__(self, data):
        self.data = data

    def _asdict(self):
        return dict(self.data)


class FakeSession:
    def __init__(self):
        self.queries = []

    def execute(self, query, params=None):
        self.queries.append((query, params))
        return [FakeRow({"snapshot_ts": datetime(2026, 1, 1, tzinfo=timezone.utc)}), {"snapshot_ts": None}]


def test_cassandra_reader():
    session = FakeSession()
    reader = dependencies.CassandraReader(session, "mobility")
    rows = reader.vehicle_history("b1", "2026-01-01", 10)
    assert len(rows) == 2
    assert "mobility.vehicle_history_by_day" in session.queries[0][0]
    reader.ping()
    assert "system.local" in session.queries[1][0]


def test_get_engine_and_connection(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    dependencies.get_engine.cache_clear()
    monkeypatch.setattr(dependencies, "create_engine",
                        lambda url, **kw: create_engine(url, poolclass=StaticPool))
    try:
        generator = dependencies.get_connection()
        conn = next(generator)
        assert conn.exec_driver_sql("select 1").scalar_one() == 1
        generator.close()
    finally:
        dependencies.get_engine.cache_clear()
