"""API REST Real-Time Urban Mobility Intelligence (FastAPI).

Documentation interactive : /docs (Swagger) et /redoc.
Métriques Prometheus : /metrics.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app import repository as repo
from backend.app import schemas
from backend.app.dependencies import CassandraReader, get_cassandra, get_connection, get_engine
from mobility_core import rules
from mobility_core.settings import as_utc, env_list, env_str, utc_now

logger = logging.getLogger("backend")
APP_VERSION = env_str("APP_VERSION", "dev")

HTTP_REQUESTS = Counter(
    "mobility_api_http_requests_total", "Requêtes HTTP traitées.", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "mobility_api_http_request_duration_seconds",
    "Latence des requêtes HTTP.",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)

app = FastAPI(
    title="Real-Time Urban Mobility Intelligence API",
    description="KPI, distributions, carte et historique de la flotte Dott à Paris.",
    version=APP_VERSION,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=env_list("CORS_ALLOW_ORIGINS", "http://localhost:8501"),
    allow_methods=["GET"],
    allow_headers=["*"],
)

ConnDep = Annotated[Connection, Depends(get_connection)]
ERRORS: dict[int | str, dict[str, Any]] = {503: {"model": schemas.ErrorResponse}}


@app.middleware("http")
async def prometheus_middleware(request: Request, call_next: Any) -> Response:
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        HTTP_LATENCY.labels(request.method, route_path).observe(time.perf_counter() - started)
        HTTP_REQUESTS.labels(request.method, route_path, str(status)).inc()


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Erreur base de données : %s", exc)
    return JSONResponse(status_code=503, content={"detail": "Base de données indisponible."})


def vehicle_filters(
    min_battery: Annotated[float | None, Query(ge=0, le=100, description="Batterie minimale (%)")] = None,
    max_battery: Annotated[float | None, Query(ge=0, le=100, description="Batterie maximale (%)")] = None,
    min_range_km: Annotated[float | None, Query(ge=0, description="Autonomie minimale (km)")] = None,
    max_range_km: Annotated[float | None, Query(ge=0, description="Autonomie maximale (km)")] = None,
    available: Annotated[bool | None, Query(description="true = ni désactivé ni réservé")] = None,
    status: Annotated[str | None, Query(description="available | reserved | disabled")] = None,
    vehicle_type: Annotated[str | None, Query(description="Type de véhicule GBFS")] = None,
    battery_level: Annotated[str | None, Query(description="critical | low | ok | unknown")] = None,
) -> repo.VehicleFilters:
    if min_battery is not None and max_battery is not None and min_battery > max_battery:
        raise HTTPException(422, "min_battery doit être inférieur ou égal à max_battery.")
    if min_range_km is not None and max_range_km is not None and min_range_km > max_range_km:
        raise HTTPException(422, "min_range_km doit être inférieur ou égal à max_range_km.")
    if status is not None and status not in rules.VEHICLE_STATUSES:
        raise HTTPException(422, f"status doit valoir : {', '.join(rules.VEHICLE_STATUSES)}.")
    if battery_level is not None and battery_level not in rules.BATTERY_LEVELS:
        raise HTTPException(422, f"battery_level doit valoir : {', '.join(rules.BATTERY_LEVELS)}.")
    return repo.VehicleFilters(
        min_battery, max_battery, min_range_km, max_range_km, available, status, vehicle_type, battery_level
    )


FiltersDep = Annotated[repo.VehicleFilters, Depends(vehicle_filters)]


# --------------------------------------------------------------------------- santé
@app.get("/api/health/live", tags=["santé"], summary="Liveness : le processus répond")
def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/api/health/ready", tags=["santé"], summary="Readiness : PostgreSQL joignable", responses=ERRORS)
def ready(conn: ConnDep) -> dict[str, str]:
    repo.ping(conn)
    return {"status": "ready"}


@app.get("/api/health", response_model=schemas.Health, tags=["santé"], summary="État détaillé du service")
def health(
    response: Response,
    cassandra: Annotated[CassandraReader | None, Depends(get_cassandra)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    database, last_ok = "ok", None
    try:
        with engine.connect() as conn:
            repo.ping(conn)
            last = repo.latest_ingestion(conn)
        last_ok = last["last_successful_ingestion"] if last else None
    except SQLAlchemyError:
        database = "unavailable"
    cassandra_state = "disabled" if cassandra is None else "ok"
    if cassandra is not None:
        try:
            cassandra.ping()
        except Exception:  # noqa: BLE001
            cassandra_state = "unavailable"
    status = "ok" if database == "ok" and cassandra_state != "unavailable" else "degraded"
    if database != "ok":
        response.status_code = 503
    return {
        "status": status,
        "version": APP_VERSION,
        "database": database,
        "cassandra": cassandra_state,
        "last_successful_ingestion": last_ok,
    }


# --------------------------------------------------------------------------- véhicules
@app.get("/api/vehicles", response_model=schemas.VehiclePage, tags=["véhicules"], responses=ERRORS)
def vehicles(
    conn: ConnDep,
    filters: FiltersDep,
    limit: Annotated[int, Query(ge=1, le=10000)] = 1000,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Véhicules courants filtrés, triés par batterie croissante (les plus critiques d'abord)."""
    total, items = repo.list_vehicles(conn, filters, limit, offset)
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@app.get("/api/vehicles/critical", response_model=schemas.VehiclePage, tags=["véhicules"], responses=ERRORS)
def critical_vehicles(
    conn: ConnDep,
    limit: Annotated[int, Query(ge=1, le=10000)] = 1000,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Cas d'usage : tous les véhicules dont la batterie est strictement inférieure à 20 %."""
    filters = repo.VehicleFilters(battery_level=rules.LEVEL_CRITICAL)
    total, items = repo.list_vehicles(conn, filters, limit, offset)
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@app.get("/api/vehicles/{bike_id}", response_model=schemas.Vehicle, tags=["véhicules"],
         responses={404: {"model": schemas.ErrorResponse}})
def vehicle(bike_id: str, conn: ConnDep) -> dict[str, Any]:
    found = repo.get_vehicle(conn, bike_id)
    if found is None:
        raise HTTPException(404, f"Véhicule {bike_id} introuvable dans le snapshot courant.")
    return found


@app.get("/api/vehicles/{bike_id}/history", response_model=schemas.VehicleHistory, tags=["véhicules"],
         responses=ERRORS)
def vehicle_history(
    bike_id: str,
    cassandra: Annotated[CassandraReader | None, Depends(get_cassandra)],
    day: Annotated[date | None, Query(description="Jour (UTC), défaut : aujourd'hui")] = None,
    limit: Annotated[int, Query(ge=1, le=2000)] = 500,
) -> dict[str, Any]:
    """Historique détaillé d'un véhicule, lu dans Cassandra (snapshots)."""
    if cassandra is None:
        raise HTTPException(503, "Historique Cassandra indisponible.")
    target = day or utc_now().date()
    try:
        points = cassandra.vehicle_history(bike_id, target, limit)
    except Exception as exc:  # noqa: BLE001
        logger.error("Lecture Cassandra impossible : %s", exc)
        raise HTTPException(503, "Historique Cassandra indisponible.") from exc
    for point in points:
        point["snapshot_ts"] = as_utc(point["snapshot_ts"])
    return {"bike_id": bike_id, "date": target.isoformat(), "points": points}


@app.get("/api/vehicle-types", response_model=list[str], tags=["véhicules"])
def vehicle_types(conn: ConnDep) -> list[str]:
    return sorted(repo.group_count(conn, repo.VehicleFilters(), "vehicle_type"))


# --------------------------------------------------------------------------- KPI et statistiques
@app.get("/api/kpis", response_model=schemas.Kpis, tags=["statistiques"], responses=ERRORS)
def kpis(conn: ConnDep, filters: FiltersDep) -> dict[str, Any]:
    return repo.compute_kpis(conn, filters)


@app.get("/api/stats/battery-distribution", response_model=schemas.Distribution, tags=["statistiques"])
def battery_distribution(
    conn: ConnDep, filters: FiltersDep, bin_size: Annotated[float, Query(gt=0, le=50)] = 10
) -> dict[str, Any]:
    return {"unit": "%", "buckets": repo.histogram(conn, filters, "battery_pct", bin_size, 100)}


@app.get("/api/stats/range-distribution", response_model=schemas.Distribution, tags=["statistiques"])
def range_distribution(
    conn: ConnDep,
    filters: FiltersDep,
    bin_size: Annotated[float, Query(gt=0, le=50)] = 5,
    max_km: Annotated[float, Query(gt=0, le=500)] = 80,
) -> dict[str, Any]:
    return {"unit": "km", "buckets": repo.histogram(conn, filters, "range_km", bin_size, max_km)}


@app.get("/api/stats/status-distribution", response_model=schemas.CountMap, tags=["statistiques"])
def status_distribution(conn: ConnDep, filters: FiltersDep) -> dict[str, Any]:
    return {"counts": repo.group_count(conn, filters, "status")}


@app.get("/api/stats/battery-levels", response_model=schemas.CountMap, tags=["statistiques"])
def battery_levels(conn: ConnDep, filters: FiltersDep) -> dict[str, Any]:
    return {"counts": repo.group_count(conn, filters, "battery_level")}


@app.get("/api/stats/vehicle-types", response_model=schemas.CountMap, tags=["statistiques"])
def vehicle_type_distribution(conn: ConnDep, filters: FiltersDep) -> dict[str, Any]:
    return {"counts": repo.group_count(conn, filters, "vehicle_type")}


@app.get("/api/stats/history", response_model=schemas.History, tags=["statistiques"])
def history(
    conn: ConnDep,
    start: Annotated[datetime | None, Query(description="Début de période (ISO 8601)")] = None,
    end: Annotated[datetime | None, Query(description="Fin de période (ISO 8601)")] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 720,
) -> dict[str, Any]:
    """Évolution de la batterie moyenne et du nombre de véhicules critiques (une ligne par collecte)."""
    start, end = as_utc(start), as_utc(end)
    if start and end and start > end:
        raise HTTPException(422, "start doit précéder end.")
    return {"points": repo.kpi_history(conn, start, end, limit)}


# --------------------------------------------------------------------------- contexte
@app.get("/api/weather/latest", response_model=schemas.Weather, tags=["contexte"],
         responses={404: {"model": schemas.ErrorResponse}})
def weather_latest(conn: ConnDep) -> dict[str, Any]:
    found = repo.latest_weather(conn)
    if found is None:
        raise HTTPException(404, "Aucune observation météo disponible.")
    return found


@app.get("/api/ingestion/latest", response_model=schemas.Ingestion, tags=["contexte"],
         responses={404: {"model": schemas.ErrorResponse}})
def ingestion_latest(conn: ConnDep) -> dict[str, Any]:
    found = repo.latest_ingestion(conn)
    if found is None:
        raise HTTPException(404, "Aucune ingestion enregistrée.")
    return found


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
