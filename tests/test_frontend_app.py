"""Test de rendu du dashboard Streamlit (AppTest) avec une API simulée."""
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from frontend.api_client import ApiError, MobilityApi

APP_FILE = Path(__file__).resolve().parents[1] / "frontend" / "app.py"
VEHICLES = [
    {"bike_id": "b-critical", "vehicle_type": "dott_bicycle", "lat": 48.85, "lon": 2.35, "battery_pct": 12.0,
     "range_km": 9.0, "battery_level": "critical", "status": "available", "is_available": True,
     "last_reported": "2026-12-06T12:00:00Z"},
    {"bike_id": "b-ok", "vehicle_type": "dott_bicycle", "lat": 48.86, "lon": 2.36, "battery_pct": 80.0,
     "range_km": 60.0, "battery_level": "ok", "status": "reserved", "is_available": False,
     "last_reported": "2026-12-06T12:00:00Z"},
]
KPIS = {"total": 2, "available": 1, "critical": 1, "disabled": 0, "reserved": 1, "avg_battery_pct": 46.0,
        "avg_range_km": 34.5, "snapshot_ts": "2026-12-06T12:00:00Z"}
DIST = {"unit": "%", "buckets": [{"start": 0, "end": 50, "count": 1}, {"start": 50, "end": 100, "count": 1}]}


@pytest.fixture
def fake_api(monkeypatch):
    calls = []

    def stub(name, value):
        def method(self, *args, **kwargs):
            calls.append((name, args))
            return value
        monkeypatch.setattr(MobilityApi, name, method)

    stub("kpis", KPIS)
    stub("vehicles", {"total": 2, "items": VEHICLES})
    stub("battery_distribution", DIST)
    stub("range_distribution", {**DIST, "unit": "km"})
    stub("status_distribution", {"available": 1, "reserved": 1})
    stub("battery_levels", {"critical": 1, "ok": 1})
    stub("type_distribution", {"dott_bicycle": 2})
    stub("history", [{"snapshot_ts": "2026-12-06T11:58:00Z", "avg_battery_pct": 45.0, "critical": 2},
                     {"snapshot_ts": "2026-12-06T12:00:00Z", "avg_battery_pct": 46.0, "critical": 1}])
    stub("vehicle_types", ["dott_bicycle"])
    stub("weather", {"temperature_c": 7.5, "humidity_pct": 81, "precipitation_mm": 0.2, "wind_speed_kmh": 12.4})
    stub("ingestion", {"status": "partial", "error": "météo: down",
                       "last_successful_ingestion": "2026-12-06T12:00:00Z"})
    return calls


def run_app(**session_state):
    at = AppTest.from_file(str(APP_FILE), default_timeout=60)
    for key, value in session_state.items():
        at.session_state[key] = value
    return at.run()


def test_dashboard_renders_kpis_and_charts(fake_api):
    at = run_app()
    assert not at.exception
    labels = {m.label: m.value for m in at.metric}
    assert labels["Véhicules"] == "2"
    assert labels["Critiques (< 20 %)"] == "1"
    assert labels["Batterie moyenne"] == "46,0 %"
    assert labels["Dernière ingestion réussie"] == "06/12/2026 13:00:00"
    assert any("partial" in w.value for w in at.warning)


def test_critical_toggle_sends_battery_level_filter(fake_api):
    at = run_app()
    at.toggle(key="critical_only").set_value(True).run()
    assert not at.exception
    kpi_calls = [args for name, args in fake_api if name == "kpis"]
    assert kpi_calls[-1][0] == {"battery_level": "critical"}


def test_manual_refresh_and_auto_refresh_off(fake_api):
    at = run_app()
    at.toggle[1].set_value(False).run()  # rafraîchissement automatique désactivé
    at.button[0].click().run()
    assert not at.exception


def test_dashboard_shows_error_when_api_down(monkeypatch):
    def down(self, *args, **kwargs):
        raise ApiError("API injoignable")

    for name in ("kpis", "vehicle_types"):
        monkeypatch.setattr(MobilityApi, name, down)
    at = run_app()
    assert not at.exception
    assert "API injoignable" in at.error[0].value


def test_dashboard_empty_fleet(fake_api, monkeypatch):
    monkeypatch.setattr(MobilityApi, "vehicles", lambda self, *a, **k: {"total": 0, "items": []})
    monkeypatch.setattr(MobilityApi, "history", lambda self, *a, **k: [])
    monkeypatch.setattr(MobilityApi, "weather", lambda self, *a, **k: None)
    monkeypatch.setattr(MobilityApi, "ingestion", lambda self, *a, **k: None)
    at = run_app()
    assert not at.exception
    infos = " ".join(i.value for i in at.info)
    assert "Aucun véhicule" in infos and "Historique insuffisant" in infos and "Aucune ingestion" in infos
