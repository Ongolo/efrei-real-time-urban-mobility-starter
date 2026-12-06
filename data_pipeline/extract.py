"""Extraction : appels aux sources Dott GBFS et Open-Meteo avec reprise sur erreur.

Les clients HTTP du starter kit (``starter/api``) sont réutilisés ; cette couche
ajoute des tentatives répétées avec attente exponentielle et des métriques.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, TypeVar

from data_pipeline import metrics
from starter.api.dott_api import GBFSError, get_vehicles
from starter.api.weather_api import WeatherAPIError, get_current_weather

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ExtractionError(RuntimeError):
    """Échec définitif d'une extraction après toutes les tentatives."""


def with_retry(
    func: Callable[[], T],
    *,
    source: str,
    retries: int,
    backoff_seconds: float,
    retry_on: tuple[type[BaseException], ...],
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Exécute ``func`` jusqu'à ``retries`` fois (attente 1x, 2x, 4x ``backoff``)."""
    attempts = max(1, retries)
    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except retry_on as exc:
            last_error = exc
            metrics.SOURCE_ERRORS.labels(source=source).inc()
            logger.warning("Source %s : tentative %d/%d échouée (%s)", source, attempt, attempts, exc)
            if attempt < attempts:
                sleep(backoff_seconds * (2 ** (attempt - 1)))
    raise ExtractionError(f"Source {source} indisponible après {attempts} tentative(s) : {last_error}")


def extract_vehicles(retries: int = 3, backoff_seconds: float = 2.0, **kwargs: Any) -> list[dict[str, Any]]:
    return with_retry(
        get_vehicles,
        source="dott",
        retries=retries,
        backoff_seconds=backoff_seconds,
        retry_on=(GBFSError,),
        **kwargs,
    )


def extract_weather(
    latitude: float,
    longitude: float,
    retries: int = 3,
    backoff_seconds: float = 2.0,
    **kwargs: Any,
) -> dict[str, Any]:
    return with_retry(
        lambda: get_current_weather(latitude=latitude, longitude=longitude),
        source="open_meteo",
        retries=retries,
        backoff_seconds=backoff_seconds,
        retry_on=(WeatherAPIError,),
        **kwargs,
    )
