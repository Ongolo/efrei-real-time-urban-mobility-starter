"""Chargement PostgreSQL : état courant, agrégats, météo et journal d'ingestion.

Stratégie d'alimentation :
- ``vehicles_current`` est remplacée intégralement dans UNE transaction
  (DELETE + INSERT) : l'API lit toujours un état cohérent, et un véhicule absent
  du flux disparaît de l'état courant ;
- ``fleet_kpi_history`` et ``weather_observations`` reçoivent une ligne par collecte ;
- ``ingestion_runs`` trace chaque exécution, réussie ou non.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, create_engine, delete, insert

from mobility_core.db_schema import (
    fleet_kpi_history,
    ingestion_runs,
    metadata,
    vehicles_current,
    weather_observations,
)


class PostgresLoader:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @classmethod
    def from_url(cls, url: str) -> "PostgresLoader":
        return cls(create_engine(url, pool_pre_ping=True, future=True))

    def ensure_schema(self) -> None:
        metadata.create_all(self.engine)

    def replace_current_vehicles(self, records: list[dict[str, Any]]) -> int:
        with self.engine.begin() as conn:
            conn.execute(delete(vehicles_current))
            if records:
                conn.execute(insert(vehicles_current), records)
        return len(records)

    def insert_kpis(self, kpis: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(fleet_kpi_history), [kpis])

    def insert_weather(self, weather: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(weather_observations), [weather])

    def record_run(self, run: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(ingestion_runs), [run])
