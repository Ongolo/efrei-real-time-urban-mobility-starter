"""Orchestration du pipeline ETL : extraction -> transformation -> chargement.

Usage :
    python -m data_pipeline.run            # boucle périodique (INGESTION_INTERVAL_SECONDS)
    python -m data_pipeline.run --once     # une seule collecte (tests, CronJob)

Politique d'erreurs :
- source véhicules indisponible  -> exécution « failed », aucune donnée écrasée ;
- météo indisponible             -> exécution « partial », véhicules chargés ;
- Cassandra indisponible         -> exécution « partial », PostgreSQL chargé ;
- PostgreSQL indisponible        -> exécution « failed ».
"""
from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from data_pipeline import metrics
from data_pipeline.config import PipelineSettings
from data_pipeline.extract import ExtractionError, extract_vehicles, extract_weather
from data_pipeline.transform import (
    compute_fleet_kpis,
    dataframe_to_records,
    transform_vehicles,
    transform_weather,
)
from mobility_core.settings import utc_now

logger = logging.getLogger("data_pipeline")


class SnapshotStore(Protocol):
    def write_snapshot(self, records: list[dict[str, Any]], snapshot_ts: Any) -> int: ...


@dataclass
class RunResult:
    status: str
    vehicles_raw: int = 0
    vehicles_kept: int = 0
    rejected: int = 0
    duration_seconds: float = 0.0
    errors: list[str] = field(default_factory=list)


def run_once(
    settings: PipelineSettings,
    postgres: Any,
    cassandra: SnapshotStore | None,
    vehicles_extractor: Callable[[], list[dict[str, Any]]] | None = None,
    weather_extractor: Callable[[], dict[str, Any]] | None = None,
) -> RunResult:
    started = time.monotonic()
    now = utc_now()
    snapshot_ts = now.replace(microsecond=now.microsecond // 1000 * 1000)  # précision Cassandra (ms)
    vehicles_extractor = vehicles_extractor or (
        lambda: extract_vehicles(settings.max_retries, settings.retry_backoff_seconds)
    )
    weather_extractor = weather_extractor or (
        lambda: extract_weather(
            settings.weather_latitude,
            settings.weather_longitude,
            settings.max_retries,
            settings.retry_backoff_seconds,
        )
    )
    result = RunResult(status="success")

    try:
        raw_vehicles = vehicles_extractor()
    except ExtractionError as exc:
        result.status = "failed"
        result.errors.append(str(exc))
        return _finish(result, postgres, snapshot_ts, started)

    df, report = transform_vehicles(raw_vehicles, snapshot_ts)
    records = dataframe_to_records(df)
    result.vehicles_raw, result.vehicles_kept, result.rejected = report.raw, report.kept, report.rejected
    for reason in ("missing_id", "duplicates", "invalid_coordinates"):
        count = getattr(report, reason)
        if count:
            metrics.ROWS_REJECTED.labels(reason=reason).inc(count)
    logger.info("Qualité des données : %s", report.as_dict())

    weather = None
    try:
        weather = transform_weather(weather_extractor(), snapshot_ts)
    except (ExtractionError, ValueError) as exc:
        result.status = "partial"
        result.errors.append(f"météo: {exc}")

    try:
        postgres.replace_current_vehicles(records)
        postgres.insert_kpis(compute_fleet_kpis(df, snapshot_ts))
        if weather:
            postgres.insert_weather(weather)
    except Exception as exc:  # noqa: BLE001 - toute erreur SGBD rend l'exécution invalide
        metrics.STORAGE_ERRORS.labels(store="postgres").inc()
        result.status = "failed"
        result.errors.append(f"postgres: {exc}")
        return _finish(result, postgres, snapshot_ts, started)

    if cassandra is None:
        result.status = "partial"
        result.errors.append("cassandra: non connecté")
    else:
        try:
            cassandra.write_snapshot(records, snapshot_ts)
        except Exception as exc:  # noqa: BLE001 - l'historisation ne bloque pas l'état courant
            metrics.STORAGE_ERRORS.labels(store="cassandra").inc()
            result.status = "partial"
            result.errors.append(f"cassandra: {exc}")

    metrics.VEHICLES_INGESTED.set(report.kept)
    metrics.LAST_SUCCESS.set(snapshot_ts.timestamp())
    return _finish(result, postgres, snapshot_ts, started)


def _finish(result: RunResult, postgres: Any, snapshot_ts: Any, started: float) -> RunResult:
    result.duration_seconds = round(time.monotonic() - started, 3)
    metrics.RUNS.labels(status=result.status).inc()
    metrics.RUN_DURATION.observe(result.duration_seconds)
    try:
        postgres.record_run(
            {
                "snapshot_ts": snapshot_ts,
                "status": result.status,
                "vehicles_raw": result.vehicles_raw,
                "vehicles_kept": result.vehicles_kept,
                "rejected": result.rejected,
                "duration_seconds": result.duration_seconds,
                "error": "; ".join(result.errors)[:2000] or None,
            }
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Impossible de journaliser l'exécution : %s", exc)
    log = logger.info if result.status == "success" else logger.warning
    log("Collecte %s : %s (%d véhicules, %.2fs) %s", snapshot_ts.isoformat(), result.status,
        result.vehicles_kept, result.duration_seconds, result.errors or "")
    return result


def connect_cassandra(settings: PipelineSettings) -> Any:
    """Connexion Cassandra tolérante : le pipeline démarre même si le cluster n'est pas prêt."""
    if not settings.cassandra_enabled:
        return None
    from data_pipeline.load_cassandra import connect

    try:
        return connect(settings)
    except Exception as exc:  # noqa: BLE001
        metrics.STORAGE_ERRORS.labels(store="cassandra").inc()
        logger.error("Cassandra indisponible (%s), nouvelle tentative à la prochaine collecte.", exc)
        return None


def run_forever(settings: PipelineSettings, stop: threading.Event, iterations: int | None = None) -> int:
    from data_pipeline.load_postgres import PostgresLoader

    postgres = PostgresLoader.from_url(settings.postgres_url)
    postgres.ensure_schema()
    cassandra = None
    count = 0
    while not stop.is_set():
        if cassandra is None:
            cassandra = connect_cassandra(settings)
        run_once(settings, postgres, cassandra)
        if cassandra is not None and hasattr(cassandra, "update_node_metrics"):
            try:
                cassandra.update_node_metrics()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Lecture de l'état des nœuds Cassandra impossible : %s", exc)
        count += 1
        if iterations is not None and count >= iterations:
            break
        stop.wait(settings.interval_seconds)
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline ETL Real-Time Urban Mobility")
    parser.add_argument("--once", action="store_true", help="exécuter une seule collecte")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    settings = PipelineSettings.from_env()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if not args.once:
        from prometheus_client import start_http_server

        start_http_server(settings.metrics_port)
        logger.info("Métriques Prometheus sur :%d/metrics", settings.metrics_port)
    run_forever(settings, stop, iterations=1 if args.once else None)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
