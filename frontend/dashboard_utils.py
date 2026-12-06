"""Fonctions de préparation des données du dashboard (sans dépendance Streamlit)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from mobility_core import rules

PARIS_TZ = ZoneInfo("Europe/Paris")
STATUS_LABELS = {
    rules.STATUS_AVAILABLE: "Disponible",
    rules.STATUS_RESERVED: "Réservé",
    rules.STATUS_DISABLED: "Désactivé",
}
AVAILABILITY_CHOICES = {"Tous": None, "Disponibles": True, "Indisponibles": False}
PERIOD_CHOICES = {"1 heure": 1, "6 heures": 6, "24 heures": 24, "7 jours": 168, "Tout l'historique": None}


def build_filters(
    battery_range: tuple[float, float],
    range_km: tuple[float, float],
    max_range_slider: float,
    availability: str,
    vehicle_type: str,
    critical_only: bool,
) -> dict[str, Any]:
    """Traduit l'état des widgets en paramètres de requête de l'API."""
    filters: dict[str, Any] = {}
    if critical_only:
        filters["battery_level"] = rules.LEVEL_CRITICAL
    else:
        low, high = battery_range
        if low > 0:
            filters["min_battery"] = low
        if high < 100:
            filters["max_battery"] = high
    low_km, high_km = range_km
    if low_km > 0:
        filters["min_range_km"] = low_km
    if high_km < max_range_slider:
        filters["max_range_km"] = high_km
    available = AVAILABILITY_CHOICES.get(availability)
    if available is not None:
        filters["available"] = str(available).lower()
    if vehicle_type and vehicle_type != "Tous":
        filters["vehicle_type"] = vehicle_type
    return filters


def period_bounds(label: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    hours = PERIOD_CHOICES.get(label)
    if hours is None:
        return None, None
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(hours=hours)).isoformat(), now.isoformat()


def battery_color(battery_pct: float | None) -> str:
    return rules.LEVEL_COLORS[rules.battery_level(battery_pct)]


def vehicles_frame(items: list[dict[str, Any]]) -> pd.DataFrame:
    columns = ["bike_id", "vehicle_type", "lat", "lon", "battery_pct", "range_km", "battery_level",
               "status", "is_available", "last_reported"]
    df = pd.DataFrame(items, columns=columns)
    if df.empty:
        return df
    df["color"] = [battery_color(b) for b in df["battery_pct"]]
    df["status_label"] = df["status"].map(STATUS_LABELS).fillna(df["status"])
    df["level_label"] = df["battery_level"].map(rules.LEVEL_LABELS).fillna(df["battery_level"])
    return df


def buckets_frame(distribution: dict[str, Any]) -> pd.DataFrame:
    unit = distribution.get("unit", "")
    rows = []
    for bucket in distribution.get("buckets", []):
        end = bucket.get("end")
        label = f"{bucket['start']:g}–{end:g} {unit}" if end is not None else f"> {bucket['start']:g} {unit}"
        rows.append({"intervalle": label, "véhicules": bucket["count"]})
    return pd.DataFrame(rows, columns=["intervalle", "véhicules"])


def counts_frame(counts: dict[str, int], labels: dict[str, str] | None = None) -> pd.DataFrame:
    labels = labels or {}
    rows = [{"catégorie": labels.get(key, key), "véhicules": value} for key, value in counts.items()]
    return pd.DataFrame(rows, columns=["catégorie", "véhicules"])


def history_frame(points: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(points)
    if df.empty:
        return df
    df["snapshot_ts"] = pd.to_datetime(df["snapshot_ts"], utc=True).dt.tz_convert(PARIS_TZ)
    return df


def format_local(ts: str | None) -> str:
    """Formate un horodatage ISO (UTC) en heure de Paris lisible."""
    if not ts:
        return "—"
    try:
        value = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PARIS_TZ).strftime("%d/%m/%Y %H:%M:%S")


def format_number(value: float | None, suffix: str = "", decimals: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value:.{decimals}f}{suffix}".replace(".", ",")


def popup_html(vehicle: dict[str, Any]) -> str:
    """Fiche de détail affichée au clic sur un véhicule de la carte."""
    return (
        f"<b>{vehicle['bike_id']}</b><br>"
        f"Type : {vehicle.get('vehicle_type', '—')}<br>"
        f"Batterie : {format_number(vehicle.get('battery_pct'), ' %')}<br>"
        f"Autonomie : {format_number(vehicle.get('range_km'), ' km')}<br>"
        f"Statut : {STATUS_LABELS.get(vehicle.get('status'), vehicle.get('status'))}<br>"
        f"Dernière remontée : {format_local(vehicle.get('last_reported'))}"
    )
