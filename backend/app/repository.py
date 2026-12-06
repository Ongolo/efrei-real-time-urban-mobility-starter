"""Accès aux données PostgreSQL (lecture seule) pour l'API."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, and_, case, desc, func, select

from mobility_core import rules
from mobility_core.db_schema import (
    fleet_kpi_history,
    ingestion_runs,
    vehicles_current,
    weather_observations,
)
from mobility_core.settings import as_utc

v = vehicles_current


@dataclass(frozen=True)
class VehicleFilters:
    min_battery: float | None = None
    max_battery: float | None = None
    min_range_km: float | None = None
    max_range_km: float | None = None
    available: bool | None = None
    status: str | None = None
    vehicle_type: str | None = None
    battery_level: str | None = None

    def conditions(self) -> list[Any]:
        conds: list[Any] = []
        if self.min_battery is not None:
            conds.append(v.c.battery_pct >= self.min_battery)
        if self.max_battery is not None:
            conds.append(v.c.battery_pct <= self.max_battery)
        if self.min_range_km is not None:
            conds.append(v.c.range_km >= self.min_range_km)
        if self.max_range_km is not None:
            conds.append(v.c.range_km <= self.max_range_km)
        if self.available is not None:
            conds.append(v.c.is_available.is_(self.available))
        if self.status:
            conds.append(v.c.status == self.status)
        if self.vehicle_type:
            conds.append(v.c.vehicle_type == self.vehicle_type)
        if self.battery_level:
            conds.append(v.c.battery_level == self.battery_level)
        return conds


def _where(filters: VehicleFilters) -> Any:
    conds = filters.conditions()
    return and_(*conds) if conds else True


def _vehicle_dict(row: Any) -> dict[str, Any]:
    data = dict(row._mapping)
    data["last_reported"] = as_utc(data.get("last_reported"))
    data["snapshot_ts"] = as_utc(data.get("snapshot_ts"))
    return data


def list_vehicles(conn: Connection, filters: VehicleFilters, limit: int, offset: int) -> tuple[int, list[dict]]:
    total = conn.execute(select(func.count()).select_from(v).where(_where(filters))).scalar_one()
    rows = conn.execute(
        select(v).where(_where(filters)).order_by(v.c.battery_pct.asc().nulls_last(), v.c.bike_id).limit(limit).offset(offset)
    ).all()
    return total, [_vehicle_dict(r) for r in rows]


def get_vehicle(conn: Connection, bike_id: str) -> dict[str, Any] | None:
    row = conn.execute(select(v).where(v.c.bike_id == bike_id)).first()
    return _vehicle_dict(row) if row else None


def _count_if(condition: Any) -> Any:
    return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)


def compute_kpis(conn: Connection, filters: VehicleFilters) -> dict[str, Any]:
    row = conn.execute(
        select(
            func.count().label("total"),
            _count_if(v.c.is_available.is_(True)).label("available"),
            _count_if(v.c.battery_level == rules.LEVEL_CRITICAL).label("critical"),
            _count_if(v.c.status == rules.STATUS_DISABLED).label("disabled"),
            _count_if(v.c.status == rules.STATUS_RESERVED).label("reserved"),
            func.avg(v.c.battery_pct).label("avg_battery_pct"),
            func.avg(v.c.range_km).label("avg_range_km"),
            func.max(v.c.snapshot_ts).label("snapshot_ts"),
        ).where(_where(filters))
    ).one()
    data = dict(row._mapping)
    for key in ("avg_battery_pct", "avg_range_km"):
        data[key] = round(float(data[key]), 2) if data[key] is not None else None
    for key in ("total", "available", "critical", "disabled", "reserved"):
        data[key] = int(data[key] or 0)
    data["snapshot_ts"] = as_utc(data["snapshot_ts"])
    return data


def histogram(conn: Connection, filters: VehicleFilters, column: str, bin_size: float, upper: float) -> list[dict]:
    """Répartit les valeurs d'une colonne en intervalles [a, a+bin_size[ (dernier intervalle fermé)."""
    col = v.c[column]
    values = conn.execute(select(col).where(_where(filters), col.is_not(None))).scalars().all()
    n_bins = max(1, int(round(upper / bin_size)))
    counts = [0] * n_bins
    overflow = 0
    for value in values:
        if value > upper:
            overflow += 1
            continue
        index = min(int(value // bin_size), n_bins - 1)
        counts[index] += 1
    buckets = [
        {"start": round(i * bin_size, 2), "end": round((i + 1) * bin_size, 2), "count": c}
        for i, c in enumerate(counts)
    ]
    if overflow:
        buckets.append({"start": upper, "end": None, "count": overflow})
    return buckets


def group_count(conn: Connection, filters: VehicleFilters, column: str) -> dict[str, int]:
    col = v.c[column]
    rows = conn.execute(select(col, func.count()).where(_where(filters)).group_by(col).order_by(col)).all()
    return {str(key): int(count) for key, count in rows}


def kpi_history(conn: Connection, start: datetime | None, end: datetime | None, limit: int) -> list[dict]:
    h = fleet_kpi_history
    conds = []
    if start is not None:
        conds.append(h.c.snapshot_ts >= start)
    if end is not None:
        conds.append(h.c.snapshot_ts <= end)
    query = select(h).where(and_(*conds) if conds else True).order_by(desc(h.c.snapshot_ts)).limit(limit)
    rows = [dict(r._mapping) for r in conn.execute(query).all()]
    for row in rows:
        row["snapshot_ts"] = as_utc(row["snapshot_ts"])
    return list(reversed(rows))


def latest_weather(conn: Connection) -> dict[str, Any] | None:
    w = weather_observations
    row = conn.execute(select(w).order_by(desc(w.c.snapshot_ts)).limit(1)).first()
    if row is None:
        return None
    data = dict(row._mapping)
    data["snapshot_ts"] = as_utc(data["snapshot_ts"])
    data["observed_at"] = as_utc(data["observed_at"])
    return data


def latest_ingestion(conn: Connection) -> dict[str, Any] | None:
    r = ingestion_runs
    last_run = conn.execute(select(r).order_by(desc(r.c.id)).limit(1)).first()
    if last_run is None:
        return None
    last_ok = conn.execute(
        select(func.max(r.c.snapshot_ts)).where(r.c.status.in_(("success", "partial")))
    ).scalar_one_or_none()
    data = dict(last_run._mapping)
    data["snapshot_ts"] = as_utc(data["snapshot_ts"])
    data["last_successful_ingestion"] = as_utc(last_ok)
    return data


def ping(conn: Connection) -> None:
    conn.execute(select(1))
