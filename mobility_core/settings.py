"""Lecture de la configuration depuis les variables d'environnement.

Aucune valeur sensible n'a de valeur par défaut utilisable en production :
le mot de passe PostgreSQL est fourni par un Secret Kubernetes ou un fichier
``.env`` local non versionné.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.parse import quote_plus


def env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"La variable {name} doit être un entier (reçu {raw!r}).") from exc


def env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"La variable {name} doit être un nombre (reçu {raw!r}).") from exc


def env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in env_str(name, default).split(",") if item.strip()]


def postgres_url() -> str:
    """URL SQLAlchemy. ``DATABASE_URL`` est prioritaire (utile pour les tests)."""
    explicit = env_str("DATABASE_URL")
    if explicit:
        return explicit
    user = quote_plus(env_str("POSTGRES_USER", "mobility"))
    password = quote_plus(env_str("POSTGRES_PASSWORD"))
    host = env_str("POSTGRES_HOST", "localhost")
    port = env_int("POSTGRES_PORT", 5432)
    database = env_str("POSTGRES_DB", "mobility")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}"


def as_utc(value: datetime | None) -> datetime | None:
    """Normalise un datetime en UTC (les datetimes naïfs sont supposés UTC)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
