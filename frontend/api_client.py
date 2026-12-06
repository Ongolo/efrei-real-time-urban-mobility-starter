"""Client HTTP du dashboard : toutes les données proviennent de l'API FastAPI."""
from __future__ import annotations

import os
from typing import Any

import requests


class ApiError(RuntimeError):
    """Erreur de communication avec l'API backend."""


class MobilityApi:
    def __init__(self, base_url: str | None = None, timeout: float = 15.0, session: Any = None) -> None:
        self.base_url = (base_url or os.getenv("API_BASE_URL", "http://localhost:8000")).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

    def _get(self, path: str, params: dict[str, Any] | None = None, allow_404: bool = False) -> Any:
        url = f"{self.base_url}{path}"
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = self.session.get(url, params=clean, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiError(f"API injoignable ({url}) : {exc}") from exc
        if allow_404 and response.status_code == 404:
            return None
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiError(f"Erreur API {response.status_code} sur {path} : {detail}")
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(f"Réponse non JSON sur {path}.") from exc

    def health(self) -> dict[str, Any]:
        return self._get("/api/health")

    def kpis(self, filters: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/kpis", filters)

    def vehicles(self, filters: dict[str, Any], limit: int = 5000) -> dict[str, Any]:
        return self._get("/api/vehicles", {**filters, "limit": limit})

    def battery_distribution(self, filters: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/stats/battery-distribution", filters)

    def range_distribution(self, filters: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/stats/range-distribution", filters)

    def status_distribution(self, filters: dict[str, Any]) -> dict[str, int]:
        return self._get("/api/stats/status-distribution", filters)["counts"]

    def battery_levels(self, filters: dict[str, Any]) -> dict[str, int]:
        return self._get("/api/stats/battery-levels", filters)["counts"]

    def type_distribution(self, filters: dict[str, Any]) -> dict[str, int]:
        return self._get("/api/stats/vehicle-types", filters)["counts"]

    def history(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return self._get("/api/stats/history", {"start": start, "end": end})["points"]

    def vehicle_types(self) -> list[str]:
        return self._get("/api/vehicle-types")

    def weather(self) -> dict[str, Any] | None:
        return self._get("/api/weather/latest", allow_404=True)

    def ingestion(self) -> dict[str, Any] | None:
        return self._get("/api/ingestion/latest", allow_404=True)
