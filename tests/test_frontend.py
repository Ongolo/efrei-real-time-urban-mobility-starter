from datetime import datetime, timezone

import pytest
import requests

from frontend import dashboard_utils as du
from frontend.api_client import ApiError, MobilityApi
from mobility_core import rules


# ------------------------------------------------------------------ utilitaires
def test_build_filters_defaults_are_empty():
    assert du.build_filters((0, 100), (0.0, 80.0), 80.0, "Tous", "Tous", False) == {}


def test_build_filters_all_options():
    filters = du.build_filters((20, 60), (5.0, 40.0), 80.0, "Disponibles", "dott_bicycle", False)
    assert filters == {"min_battery": 20, "max_battery": 60, "min_range_km": 5.0, "max_range_km": 40.0,
                       "available": "true", "vehicle_type": "dott_bicycle"}


def test_build_filters_critical_only_overrides_battery_range():
    filters = du.build_filters((20, 60), (0.0, 80.0), 80.0, "Indisponibles", "Tous", True)
    assert filters == {"battery_level": "critical", "available": "false"}


def test_period_bounds():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    assert du.period_bounds("1 heure", now) == ("2026-12-06T11:00:00+00:00", "2026-12-06T12:00:00+00:00")
    assert du.period_bounds("Tout l'historique", now) == (None, None)
    start, end = du.period_bounds("24 heures")
    assert start < end


def test_battery_colors_follow_specification():
    assert du.battery_color(10) == rules.LEVEL_COLORS["critical"] == "#d62728"
    assert du.battery_color(25) == "#ff7f0e"
    assert du.battery_color(80) == "#2ca02c"
    assert du.battery_color(None) == "#7f7f7f"


def test_vehicles_frame():
    df = du.vehicles_frame([{"bike_id": "a", "vehicle_type": "t", "lat": 48.8, "lon": 2.3, "battery_pct": 10.0,
                             "range_km": 5.0, "battery_level": "critical", "status": "reserved",
                             "is_available": False, "last_reported": None}])
    assert df.loc[0, "color"] == "#d62728"
    assert df.loc[0, "status_label"] == "Réservé"
    assert df.loc[0, "level_label"] == "Critique (< 20 %)"
    assert du.vehicles_frame([]).empty


def test_buckets_and_counts_frames():
    df = du.buckets_frame({"unit": "km", "buckets": [{"start": 0, "end": 5, "count": 2},
                                                    {"start": 80, "end": None, "count": 1}]})
    assert list(df["intervalle"]) == ["0–5 km", "> 80 km"]
    counts = du.counts_frame({"available": 3}, du.STATUS_LABELS)
    assert counts.to_dict(orient="records") == [{"catégorie": "Disponible", "véhicules": 3}]
    assert du.counts_frame({"x": 1}).iloc[0]["catégorie"] == "x"


def test_history_frame_converts_to_paris_time():
    df = du.history_frame([{"snapshot_ts": "2026-12-06T12:00:00Z", "avg_battery_pct": 50, "critical": 3}])
    assert df.loc[0, "snapshot_ts"].hour == 13
    assert du.history_frame([]).empty


def test_formatters():
    assert du.format_local("2026-12-06T12:00:00Z") == "06/12/2026 13:00:00"
    assert du.format_local("2026-07-01T12:00:00") == "01/07/2026 14:00:00"  # heure d'été
    assert du.format_local(None) == "—"
    assert du.format_local("n/a") == "n/a"
    assert du.format_number(45.0, " %") == "45,0 %"
    assert du.format_number(81, " %", 0) == "81 %"
    assert du.format_number(None) == "—"


def test_popup_html_contains_details():
    html = du.popup_html({"bike_id": "b1", "vehicle_type": "dott_bicycle", "battery_pct": 12.0, "range_km": 8.5,
                          "status": "available", "last_reported": "2026-12-06T12:00:00Z"})
    assert "b1" in html and "12,0 %" in html and "8,5 km" in html and "Disponible" in html


# ------------------------------------------------------------------ client API
class FakeResponse:
    def __init__(self, status_code=200, payload=None, text="", json_error=False):
        self.status_code, self.payload, self.text, self.json_error = status_code, payload, text, json_error

    def json(self):
        if self.json_error:
            raise ValueError("not json")
        return self.payload


class FakeSession:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if self.error:
            raise self.error
        return self.response


def api_with(payload):
    session = FakeSession(FakeResponse(payload=payload))
    return MobilityApi("http://api:8000/", session=session), session


def test_client_strips_none_params_and_builds_url():
    api, session = api_with({"total": 1})
    api.kpis({"min_battery": 10, "vehicle_type": None})
    assert session.calls == [("http://api:8000/api/kpis", {"min_battery": 10})]


def test_client_endpoints():
    api, session = api_with({"counts": {"a": 1}, "points": [1], "items": []})
    assert api.status_distribution({}) == {"a": 1}
    assert api.battery_levels({}) == {"a": 1}
    assert api.type_distribution({}) == {"a": 1}
    assert api.history("s", "e") == [1]
    api.vehicles({"available": "true"})
    assert session.calls[-1][1] == {"available": "true", "limit": 5000}
    for method in (api.health, api.vehicle_types, api.weather, api.ingestion):
        method()
    api.battery_distribution({})
    api.range_distribution({})
    assert session.calls[-1][0].endswith("/api/stats/range-distribution")


def test_client_default_url(monkeypatch):
    monkeypatch.setenv("API_BASE_URL", "http://backend:8000")
    assert MobilityApi().base_url == "http://backend:8000"


def test_client_errors():
    unreachable = MobilityApi("http://x", session=FakeSession(error=requests.ConnectionError("refused")))
    with pytest.raises(ApiError, match="injoignable"):
        unreachable.health()
    http_error = MobilityApi("http://x", session=FakeSession(FakeResponse(503, {"detail": "DB down"})))
    with pytest.raises(ApiError, match="503.*DB down"):
        http_error.kpis({})
    text_error = MobilityApi("http://x", session=FakeSession(FakeResponse(500, text="oops", json_error=True)))
    with pytest.raises(ApiError, match="oops"):
        text_error.kpis({})
    not_json = MobilityApi("http://x", session=FakeSession(FakeResponse(200, json_error=True)))
    with pytest.raises(ApiError, match="non JSON"):
        not_json.kpis({})
    missing = MobilityApi("http://x", session=FakeSession(FakeResponse(404, {"detail": "none"})))
    assert missing.weather() is None
