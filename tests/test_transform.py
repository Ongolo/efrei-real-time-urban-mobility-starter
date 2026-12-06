from datetime import datetime, timezone

import pandas as pd
import pytest

from data_pipeline import transform as t
from mobility_core import rules
from tests.conftest import EPOCH, SNAPSHOT, raw_vehicle


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0.18, 18.0), (1, 100.0), (0, 0.0), (55, 55.0), (100, 100.0), (150, None), (-0.1, None),
     (None, None), ("0.5", 50.0), ("abc", None), (True, None), (float("nan"), None)],
)
def test_normalize_battery(raw, expected):
    assert t.normalize_battery(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [(14500, 14.5), (0, 0.0), (-5, None), (None, None), ("x", None)])
def test_normalize_range_km(raw, expected):
    assert t.normalize_range_km(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(True, True), (False, False), (1, True), (0, False), ("true", True), ("0", False), (None, False),
     (float("nan"), False), ([], False)],
)
def test_to_bool(raw, expected):
    assert t.to_bool(raw) is expected


def test_parse_timestamp_variants():
    expected = datetime.fromtimestamp(EPOCH, tz=timezone.utc)
    assert t.parse_timestamp(EPOCH) == expected
    assert t.parse_timestamp(EPOCH * 1000) == expected
    assert t.parse_timestamp(str(EPOCH)) == expected
    assert t.parse_timestamp("2026-12-06T12:00:00Z") == expected
    assert t.parse_timestamp("2026-12-06T12:00:00") == expected
    assert t.parse_timestamp(100) is None  # avant 2015 : invalide
    assert t.parse_timestamp("") is None
    assert t.parse_timestamp("pas une date") is None
    assert t.parse_timestamp(None) is None
    assert t.parse_timestamp(True) is None
    assert t.parse_timestamp(1e20) is None  # débordement


def test_valid_coordinates():
    assert t.valid_coordinates(48.8566, 2.3522)
    assert not t.valid_coordinates(0.0, 0.0)
    assert not t.valid_coordinates(None, 2.35)
    assert not t.valid_coordinates(48.85, 5.0)


def test_transform_vehicles_cleans_and_reports():
    raw = [
        raw_vehicle("a", 0.15, 10000),
        raw_vehicle("a", 0.50, 30000, last_reported=EPOCH + 60),  # doublon plus récent
        raw_vehicle("", 0.5, 1000),  # identifiant manquant
        raw_vehicle("far", 0.5, 1000, lat=40.0),  # hors Paris
        raw_vehicle("nolat", 0.5, 1000, lat=None),
        raw_vehicle("b", None, None, is_disabled="true", vehicle_type_id=None),
        "pas un dict",
    ]
    df, report = t.transform_vehicles(raw, SNAPSHOT)
    assert list(df["bike_id"]) == ["a", "b"]
    kept_a = df[df["bike_id"] == "a"].iloc[0]
    assert kept_a["battery_pct"] == 50.0 and kept_a["range_km"] == 30.0
    kept_b = df[df["bike_id"] == "b"].iloc[0]
    assert kept_b["status"] == rules.STATUS_DISABLED
    assert kept_b["vehicle_type"] == "unknown"
    assert kept_b["battery_level"] == rules.LEVEL_UNKNOWN
    assert report.as_dict() == {
        "raw": 7, "missing_id": 2, "duplicates": 1, "invalid_coordinates": 2,
        "missing_battery": 1, "missing_range": 1, "kept": 2, "rejected": 5,
    }


def test_transform_vehicles_empty():
    df, report = t.transform_vehicles([], SNAPSHOT)
    assert df.empty and report.kept == 0
    kpis = t.compute_fleet_kpis(df, SNAPSHOT)
    assert kpis["total"] == 0 and kpis["avg_battery_pct"] is None


def test_compute_fleet_kpis(raw_vehicles):
    df, _ = t.transform_vehicles(raw_vehicles, SNAPSHOT)
    kpis = t.compute_fleet_kpis(df, SNAPSHOT)
    assert kpis == {
        "snapshot_ts": SNAPSHOT, "total": 5, "available": 3, "disabled": 1, "reserved": 1, "critical": 1,
        "avg_battery_pct": 45.5, "avg_range_km": 33.5,
    }


def test_dataframe_to_records_native_types(raw_vehicles):
    df, _ = t.transform_vehicles(raw_vehicles, SNAPSHOT)
    records = t.dataframe_to_records(df)
    unknown = next(r for r in records if r["bike_id"] == "b-unknown")
    assert unknown["battery_pct"] is None and unknown["range_km"] is None
    assert isinstance(unknown["is_available"], bool)
    assert isinstance(unknown["last_reported"], datetime)
    nat = t.dataframe_to_records(pd.DataFrame({"last_reported": [pd.NaT]}))
    assert nat == [{"last_reported": None}]


def test_transform_weather(weather_payload):
    weather = t.transform_weather(weather_payload, SNAPSHOT)
    assert weather["temperature_c"] == 7.5
    assert weather["observed_at"] == datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)  # 13h Paris = 12h UTC


def test_transform_weather_invalid():
    with pytest.raises(ValueError):
        t.transform_weather({"latitude": 48.8}, SNAPSHOT)
    with pytest.raises(ValueError):
        t.transform_weather("pas un dict", SNAPSHOT)


def test_transform_weather_bad_timezone_falls_back(weather_payload):
    weather_payload["timezone"] = "Mars/Olympus"
    weather_payload["current"]["time"] = "2026-12-06T12:00:00Z"
    weather = t.transform_weather(weather_payload, SNAPSHOT)
    assert weather["observed_at"] == datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
