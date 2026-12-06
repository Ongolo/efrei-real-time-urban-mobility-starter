"""Modèles de réponse de l'API (documentés automatiquement dans /docs)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class Vehicle(BaseModel):
    bike_id: str
    vehicle_type: str
    lat: float
    lon: float
    battery_pct: float | None = Field(None, description="Batterie en % (0–100)")
    range_km: float | None = Field(None, description="Autonomie estimée en km")
    battery_level: str = Field(..., description="critical (<20 %), low (20–40 %), ok (≥40 %), unknown")
    is_disabled: bool
    is_reserved: bool
    is_available: bool = Field(..., description="Règle simplifiée : ni désactivé ni réservé")
    status: str
    last_reported: datetime | None = None
    snapshot_ts: datetime


class VehiclePage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Vehicle]


class Kpis(BaseModel):
    total: int
    available: int
    critical: int
    disabled: int
    reserved: int
    avg_battery_pct: float | None
    avg_range_km: float | None
    snapshot_ts: datetime | None = Field(None, description="Horodatage du snapshot courant")


class Bucket(BaseModel):
    start: float
    end: float | None
    count: int


class Distribution(BaseModel):
    unit: str
    buckets: list[Bucket]


class CountMap(BaseModel):
    counts: dict[str, int]


class KpiPoint(BaseModel):
    snapshot_ts: datetime
    total: int
    available: int
    disabled: int
    reserved: int
    critical: int
    avg_battery_pct: float | None
    avg_range_km: float | None


class History(BaseModel):
    points: list[KpiPoint]


class VehicleHistoryPoint(BaseModel):
    snapshot_ts: datetime
    lat: float | None
    lon: float | None
    battery_pct: float | None
    range_km: float | None
    status: str | None


class VehicleHistory(BaseModel):
    bike_id: str
    date: str
    points: list[VehicleHistoryPoint]


class Weather(BaseModel):
    snapshot_ts: datetime
    observed_at: datetime | None
    temperature_c: float | None
    humidity_pct: float | None
    precipitation_mm: float | None
    wind_speed_kmh: float | None


class Ingestion(BaseModel):
    snapshot_ts: datetime
    status: str
    vehicles_raw: int
    vehicles_kept: int
    rejected: int
    duration_seconds: float
    error: str | None
    last_successful_ingestion: datetime | None


class Health(BaseModel):
    status: str
    version: str
    database: str
    cassandra: str
    last_successful_ingestion: datetime | None = None


class ErrorResponse(BaseModel):
    detail: str
