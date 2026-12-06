"""Compléments de tests pour les clients du starter kit et le programme de démonstration."""
import pytest
import requests

from starter import main as starter_main
from starter.api import dott_api, weather_api


class Resp:
    def __init__(self, payload=None, http_error=False, json_error=False):
        self.payload, self.http_error, self.json_error = payload, http_error, json_error

    def raise_for_status(self):
        if self.http_error:
            raise requests.HTTPError("503")

    def json(self):
        if self.json_error:
            raise ValueError("bad json")
        return self.payload


def test_get_json_errors(monkeypatch):
    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **k: Resp(http_error=True))
    with pytest.raises(dott_api.GBFSError, match="Impossible"):
        dott_api._get_json("http://x")
    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **k: Resp(json_error=True))
    with pytest.raises(dott_api.GBFSError, match="JSON valide"):
        dott_api._get_json("http://x")
    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **k: Resp(payload=[1, 2]))
    with pytest.raises(dott_api.GBFSError, match="inattendu"):
        dott_api._get_json("http://x")


def test_feeds_flat_structure_and_missing_feed(monkeypatch):
    discovery = {"data": {"feeds": [{"name": "station_status", "url": "http://s"}, {"name": None}]}}
    monkeypatch.setattr(dott_api, "_get_json", lambda url: discovery)
    assert dott_api.discover_feeds() == {"station_status": "http://s"}
    with pytest.raises(dott_api.GBFSError, match="introuvable"):
        dott_api.get_feed("free_bike_status")


def test_station_feeds_and_invalid_payloads(monkeypatch):
    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"stations": [{"station_id": "1"}]}})
    assert dott_api.get_station_information() == [{"station_id": "1"}]
    assert dott_api.get_station_status() == [{"station_id": "1"}]
    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"stations": "x", "bikes": "x"}})
    for func in (dott_api.get_station_information, dott_api.get_station_status, dott_api.get_vehicles):
        with pytest.raises(dott_api.GBFSError):
            func()


def test_weather_http_and_json_errors(monkeypatch):
    monkeypatch.setattr(weather_api.requests, "get", lambda *a, **k: Resp(http_error=True))
    with pytest.raises(weather_api.WeatherAPIError, match="Impossible"):
        weather_api.get_current_weather()
    monkeypatch.setattr(weather_api.requests, "get", lambda *a, **k: Resp(json_error=True))
    with pytest.raises(weather_api.WeatherAPIError, match="JSON"):
        weather_api.get_current_weather()


def test_starter_main_paths(monkeypatch, capsys):
    vehicle = {"bike_id": "b1", "lat": 48.8, "lon": 2.3}
    weather = {"current": {"time": "t", "temperature_2m": 7}}
    monkeypatch.setattr(starter_main, "get_vehicles", lambda: [vehicle])
    monkeypatch.setattr(starter_main, "get_current_weather", lambda: weather)
    assert starter_main.main() == 0
    assert "sources sont accessibles" in capsys.readouterr().out

    monkeypatch.setattr(starter_main, "get_vehicles", lambda: [])
    assert starter_main.main() == 0

    def weather_down():
        raise weather_api.WeatherAPIError("down")

    monkeypatch.setattr(starter_main, "get_current_weather", weather_down)
    assert starter_main.main() == 1

    def dott_down():
        raise dott_api.GBFSError("down")

    monkeypatch.setattr(starter_main, "get_vehicles", dott_down)
    assert starter_main.main() == 1
