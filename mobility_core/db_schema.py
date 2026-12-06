"""Schéma PostgreSQL (SQLAlchemy Core) partagé par le pipeline et l'API.

Rôle de PostgreSQL dans l'architecture :
- ``vehicles_current``  : état courant de la flotte (remplacé à chaque collecte) ;
- ``fleet_kpi_history`` : un agrégat par collecte, pour les graphiques d'évolution ;
- ``weather_observations`` : météo associée à chaque collecte ;
- ``ingestion_runs``    : journal des exécutions du pipeline (traçabilité, fraîcheur).

Les snapshots détaillés véhicule par véhicule sont historisés dans Cassandra.
"""
from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

vehicles_current = Table(
    "vehicles_current",
    metadata,
    Column("bike_id", String(128), primary_key=True),
    Column("vehicle_type", String(64), nullable=False, index=True),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("battery_pct", Float, nullable=True),
    Column("range_km", Float, nullable=True),
    Column("battery_level", String(16), nullable=False, index=True),
    Column("is_disabled", Boolean, nullable=False),
    Column("is_reserved", Boolean, nullable=False),
    Column("is_available", Boolean, nullable=False, index=True),
    Column("status", String(16), nullable=False, index=True),
    Column("last_reported", DateTime(timezone=True), nullable=True),
    Column("snapshot_ts", DateTime(timezone=True), nullable=False),
)

fleet_kpi_history = Table(
    "fleet_kpi_history",
    metadata,
    Column("snapshot_ts", DateTime(timezone=True), primary_key=True),
    Column("total", Integer, nullable=False),
    Column("available", Integer, nullable=False),
    Column("disabled", Integer, nullable=False),
    Column("reserved", Integer, nullable=False),
    Column("critical", Integer, nullable=False),
    Column("avg_battery_pct", Float, nullable=True),
    Column("avg_range_km", Float, nullable=True),
)

weather_observations = Table(
    "weather_observations",
    metadata,
    Column("snapshot_ts", DateTime(timezone=True), primary_key=True),
    Column("observed_at", DateTime(timezone=True), nullable=True),
    Column("temperature_c", Float, nullable=True),
    Column("humidity_pct", Float, nullable=True),
    Column("precipitation_mm", Float, nullable=True),
    Column("wind_speed_kmh", Float, nullable=True),
)

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("snapshot_ts", DateTime(timezone=True), nullable=False, index=True),
    Column("status", String(16), nullable=False),  # success | partial | failed
    Column("vehicles_raw", Integer, nullable=False, default=0),
    Column("vehicles_kept", Integer, nullable=False, default=0),
    Column("rejected", Integer, nullable=False, default=0),
    Column("duration_seconds", Float, nullable=False, default=0.0),
    Column("error", Text, nullable=True),
)
