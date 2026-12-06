import pytest

from data_pipeline import extract
from starter.api.dott_api import GBFSError
from starter.api.weather_api import WeatherAPIError


def test_with_retry_succeeds_after_failures():
    calls, sleeps = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise GBFSError("timeout")
        return "ok"

    result = extract.with_retry(flaky, source="dott", retries=3, backoff_seconds=1.0,
                                retry_on=(GBFSError,), sleep=sleeps.append)
    assert result == "ok"
    assert sleeps == [1.0, 2.0]  # attente exponentielle


def test_with_retry_gives_up():
    def broken():
        raise GBFSError("down")

    with pytest.raises(extract.ExtractionError, match="2 tentative"):
        extract.with_retry(broken, source="dott", retries=2, backoff_seconds=0, retry_on=(GBFSError,),
                           sleep=lambda _: None)


def test_with_retry_does_not_catch_unexpected_errors():
    def bug():
        raise KeyError("bug")

    with pytest.raises(KeyError):
        extract.with_retry(bug, source="dott", retries=3, backoff_seconds=0, retry_on=(GBFSError,))


def test_extract_vehicles_uses_starter_client(monkeypatch):
    monkeypatch.setattr(extract, "get_vehicles", lambda: [{"bike_id": "x"}])
    assert extract.extract_vehicles(retries=1) == [{"bike_id": "x"}]


def test_extract_weather_passes_coordinates(monkeypatch):
    seen = {}

    def fake_weather(latitude, longitude):
        seen.update(latitude=latitude, longitude=longitude)
        return {"current": {}}

    monkeypatch.setattr(extract, "get_current_weather", fake_weather)
    assert extract.extract_weather(48.0, 2.0, retries=1) == {"current": {}}
    assert seen == {"latitude": 48.0, "longitude": 2.0}


def test_extract_weather_failure(monkeypatch):
    def fail(**_):
        raise WeatherAPIError("503")

    monkeypatch.setattr(extract, "get_current_weather", fail)
    with pytest.raises(extract.ExtractionError):
        extract.extract_weather(48.0, 2.0, retries=1, sleep=lambda _: None)
