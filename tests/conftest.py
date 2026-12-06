"""Fixtures partagées : base SQLite en mémoire, véhicules bruts réalistes, client API."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from data_pipeline.load_postgres import PostgresLoader
from data_pipeline.transform import compute_fleet_kpis, dataframe_to_records, transform_vehicles, transform_weather

SNAPSHOT = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
EPOCH = int(SNAPSHOT.timestamp())


def raw_vehicle(bike_id: str, fuel: float | None, range_m: float | None, **extra) -> dict:
    data = {
        "bike_id": bike_id,
        "vehicle_type_id": "dott_bicycle",
        "lat": 48.8566,
        "lon": 2.3522,
        "current_fuel_percent": fuel,
        "current_range_meters": range_m,
        "is_disabled": False,
        "is_reserved": False,
        "last_reported": EPOCH,
    }
    data.update(extra)
    return data


@pytest.fixture
def raw_vehicles() -> list[dict]:
    return [
        raw_vehicle("b-critical", 0.12, 9000),
        raw_vehicle("b-low", 0.35, 25000, is_reserved=True),
        raw_vehicle("b-ok", 0.80, 60000),
        raw_vehicle("b-disabled", 0.55, 40000, is_disabled=True, vehicle_type_id="dott_scooter"),
        raw_vehicle("b-unknown", None, None),
    ]


@pytest.fixture
def weather_payload() -> dict:
    return {
        "timezone": "Europe/Paris",
        "current": {
            "time": "2026-12-06T13:00",
            "temperature_2m": 7.5,
            "relative_humidity_2m": 81,
            "precipitation": 0.2,
            "wind_speed_10m": 12.4,
        },
    }


@pytest.fixture
def engine():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    PostgresLoader(eng).ensure_schema()
    return eng


@pytest.fixture
def loaded_engine(engine, raw_vehicles, weather_payload):
    """Base remplie par le vrai code de chargement (deux collectes successives)."""
    loader = PostgresLoader(engine)
    previous = SNAPSHOT - timedelta(minutes=2)
    df_prev, _ = transform_vehicles(raw_vehicles[:3], previous)
    loader.insert_kpis(compute_fleet_kpis(df_prev, previous))
    df, _ = transform_vehicles(raw_vehicles, SNAPSHOT)
    loader.replace_current_vehicles(dataframe_to_records(df))
    loader.insert_kpis(compute_fleet_kpis(df, SNAPSHOT))
    loader.insert_weather(transform_weather(weather_payload, SNAPSHOT))
    loader.record_run({"snapshot_ts": SNAPSHOT, "status": "success", "vehicles_raw": 5, "vehicles_kept": 5,
                       "rejected": 0, "duration_seconds": 1.2, "error": None})
    return engine


class FakeCassandraReader:
    def __init__(self, rows=None, fail=False):
        self.rows = rows or []
        self.fail = fail

    def vehicle_history(self, bike_id, day, limit):
        if self.fail:
            raise RuntimeError("cluster down")
        return [dict(r) for r in self.rows]

    def ping(self):
        if self.fail:
            raise RuntimeError("cluster down")


@pytest.fixture
def make_client(loaded_engine):
    from backend.app import dependencies
    from backend.app.main import app

    def factory(engine=loaded_engine, cassandra=None):
        def connection():
            with engine.connect() as conn:
                yield conn

        app.dependency_overrides[dependencies.get_connection] = connection
        app.dependency_overrides[dependencies.get_engine] = lambda: engine
        app.dependency_overrides[dependencies.get_cassandra] = lambda: cassandra
        return TestClient(app)

    yield factory
    app.dependency_overrides.clear()
