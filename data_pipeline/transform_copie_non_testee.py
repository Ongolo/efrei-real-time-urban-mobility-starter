# DÉMONSTRATION QUALITY GATE (branche test-quality-gate, jamais fusionnée) :
# copie non testée de transform.py -> duplication > 3 % et couverture du nouveau code < 80 %.
"""Transformation : validation, nettoyage et normalisation des données brutes.

Règles appliquées (détaillées dans docs/data.md) :
- ``bike_id`` obligatoire, doublons supprimés (on garde la remontée la plus récente) ;
- coordonnées obligatoires, numériques et situées dans l'emprise Paris/petite couronne ;
- ``current_fuel_percent`` : fraction [0, 1] convertie en %, valeur déjà en %
  ]1, 100] conservée, toute autre valeur => inconnue (NULL) ;
- ``current_range_meters`` : mètres convertis en km, valeurs négatives => NULL ;
- ``is_disabled`` / ``is_reserved`` : convertis en booléens (absents => False) ;
- ``last_reported`` : timestamp Unix (s ou ms) ou ISO 8601 converti en UTC.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from mobility_core import rules

# Emprise géographique acceptée (Paris intra-muros et petite couronne).
PARIS_BBOX = {"lat_min": 48.70, "lat_max": 49.05, "lon_min": 2.00, "lon_max": 2.65}
MIN_VALID_EPOCH = datetime(2015, 1, 1, tzinfo=timezone.utc).timestamp()

VEHICLE_COLUMNS = [
    "bike_id",
    "vehicle_type",
    "lat",
    "lon",
    "battery_pct",
    "range_km",
    "battery_level",
    "is_disabled",
    "is_reserved",
    "is_available",
    "status",
    "last_reported",
    "snapshot_ts",
]


@dataclass
class QualityReport:
    raw: int = 0
    missing_id: int = 0
    duplicates: int = 0
    invalid_coordinates: int = 0
    missing_battery: int = 0
    missing_range: int = 0
    kept: int = 0

    @property
    def rejected(self) -> int:
        return self.missing_id + self.duplicates + self.invalid_coordinates

    def as_dict(self) -> dict[str, int]:
        data = asdict(self)
        data["rejected"] = self.rejected
        return data


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) or math.isinf(number) else number


def normalize_battery(value: Any) -> float | None:
    """Convertit ``current_fuel_percent`` en pourcentage [0, 100]."""
    number = _to_float(value)
    if number is None or number < 0:
        return None
    if number <= 1:
        return round(number * 100, 1)
    if number <= 100:
        return round(number, 1)
    return None


def normalize_range_km(value: Any) -> float | None:
    """Convertit ``current_range_meters`` en kilomètres."""
    number = _to_float(value)
    if number is None or number < 0:
        return None
    return round(number / 1000, 2)


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and not (isinstance(value, float) and math.isnan(value))
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "t"}
    return False


def parse_timestamp(value: Any) -> datetime | None:
    """Convertit un timestamp Unix (secondes ou millisecondes) ou ISO 8601 en UTC."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return _ensure_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))
        except ValueError:
            value = text  # peut être un nombre sous forme de texte
    number = _to_float(value)
    if number is None:
        return None
    if number > 1e12:  # millisecondes
        number /= 1000
    if number < MIN_VALID_EPOCH:
        return None
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def valid_coordinates(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    return (
        PARIS_BBOX["lat_min"] <= lat <= PARIS_BBOX["lat_max"]
        and PARIS_BBOX["lon_min"] <= lon <= PARIS_BBOX["lon_max"]
    )


def _normalize_record(raw: dict[str, Any], snapshot_ts: datetime) -> dict[str, Any]:
    is_disabled = to_bool(raw.get("is_disabled"))
    is_reserved = to_bool(raw.get("is_reserved"))
    battery_pct = normalize_battery(raw.get("current_fuel_percent"))
    vehicle_type = raw.get("vehicle_type_id")
    return {
        "bike_id": str(raw.get("bike_id") or "").strip(),
        "vehicle_type": str(vehicle_type).strip() if vehicle_type else "unknown",
        "lat": _to_float(raw.get("lat")),
        "lon": _to_float(raw.get("lon")),
        "battery_pct": battery_pct,
        "range_km": normalize_range_km(raw.get("current_range_meters")),
        "battery_level": rules.battery_level(battery_pct),
        "is_disabled": is_disabled,
        "is_reserved": is_reserved,
        "is_available": rules.is_available(is_disabled, is_reserved),
        "status": rules.vehicle_status(is_disabled, is_reserved),
        "last_reported": parse_timestamp(raw.get("last_reported")),
        "snapshot_ts": snapshot_ts,
    }


def transform_vehicles(
    raw_vehicles: list[dict[str, Any]], snapshot_ts: datetime
) -> tuple[pd.DataFrame, QualityReport]:
    """Nettoie la liste brute et retourne un DataFrame normalisé + un rapport qualité."""
    report = QualityReport(raw=len(raw_vehicles))
    records = [
        _normalize_record(item, snapshot_ts) for item in raw_vehicles if isinstance(item, dict)
    ]
    report.missing_id = report.raw - len(records)  # éléments non exploitables
    df = pd.DataFrame.from_records(records, columns=VEHICLE_COLUMNS)
    if df.empty:
        return df, report

    has_id = df["bike_id"] != ""
    report.missing_id += int((~has_id).sum())
    df = df[has_id]

    # Doublons : on conserve la remontée la plus récente de chaque véhicule.
    before = len(df)
    df = df.sort_values("last_reported", ascending=False, na_position="last")
    df = df.drop_duplicates(subset="bike_id", keep="first")
    report.duplicates = before - len(df)

    coords_ok = [valid_coordinates(lat, lon) for lat, lon in zip(df["lat"], df["lon"], strict=True)]
    report.invalid_coordinates = len(df) - sum(coords_ok)
    df = df[coords_ok]

    report.missing_battery = int(df["battery_pct"].isna().sum())
    report.missing_range = int(df["range_km"].isna().sum())
    report.kept = len(df)
    df = df.sort_values("bike_id").reset_index(drop=True)
    return df, report


def _mean_or_none(series: pd.Series) -> float | None:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    return round(float(clean.mean()), 2) if not clean.empty else None


def compute_fleet_kpis(df: pd.DataFrame, snapshot_ts: datetime) -> dict[str, Any]:
    """Agrégat de flotte stocké à chaque collecte (graphiques d'évolution)."""
    if df.empty:
        return {
            "snapshot_ts": snapshot_ts,
            "total": 0,
            "available": 0,
            "disabled": 0,
            "reserved": 0,
            "critical": 0,
            "avg_battery_pct": None,
            "avg_range_km": None,
        }
    return {
        "snapshot_ts": snapshot_ts,
        "total": len(df),
        "available": int(df["is_available"].sum()),
        "disabled": int((df["status"] == rules.STATUS_DISABLED).sum()),
        "reserved": int((df["status"] == rules.STATUS_RESERVED).sum()),
        "critical": int((df["battery_level"] == rules.LEVEL_CRITICAL).sum()),
        "avg_battery_pct": _mean_or_none(df["battery_pct"]),
        "avg_range_km": _mean_or_none(df["range_km"]),
    }


def transform_weather(payload: dict[str, Any], snapshot_ts: datetime) -> dict[str, Any]:
    """Extrait et type les champs météo utiles de la réponse Open-Meteo."""
    current = payload.get("current") if isinstance(payload, dict) else None
    if not isinstance(current, dict):
        raise ValueError("Réponse météo invalide : champ 'current' absent.")
    observed = current.get("time")
    observed_at = None
    if isinstance(observed, str) and observed:
        # Open-Meteo renvoie l'heure locale (timezone=Europe/Paris) sans offset.
        tz_name = payload.get("timezone") or "UTC"
        try:
            from zoneinfo import ZoneInfo

            observed_at = datetime.fromisoformat(observed).replace(tzinfo=ZoneInfo(tz_name))
            observed_at = observed_at.astimezone(timezone.utc)
        except (ValueError, KeyError):
            observed_at = parse_timestamp(observed)
    return {
        "snapshot_ts": snapshot_ts,
        "observed_at": observed_at,
        "temperature_c": _to_float(current.get("temperature_2m")),
        "humidity_pct": _to_float(current.get("relative_humidity_2m")),
        "precipitation_mm": _to_float(current.get("precipitation")),
        "wind_speed_kmh": _to_float(current.get("wind_speed_10m")),
    }


def dataframe_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convertit le DataFrame en dictionnaires Python natifs (NaN => None)."""
    records = []
    for row in df.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            if value is pd.NaT or (isinstance(value, float) and math.isnan(value)):
                clean[key] = None
            elif isinstance(value, pd.Timestamp):
                clean[key] = value.to_pydatetime()
            elif hasattr(value, "item") and not isinstance(value, (str, bytes)):
                clean[key] = value.item()  # numpy -> type natif
            else:
                clean[key] = value
        records.append(clean)
    return records
