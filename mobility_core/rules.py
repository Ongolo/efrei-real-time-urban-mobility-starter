"""Règles métier partagées par le pipeline, l'API et le dashboard.

Ces règles sont centralisées ici pour qu'une seule définition fasse foi.

Disponibilité (règle simplifiée, documentée dans docs/data.md) :
    un véhicule est considéré « disponible » s'il n'est ni désactivé
    (``is_disabled``) ni réservé (``is_reserved``). Ce n'est PAS une garantie
    de disponibilité commerciale : le flux GBFS peut être en retard, et un
    véhicule non désactivé peut être inaccessible sur le terrain.
"""
from __future__ import annotations

import math
from typing import Any

CRITICAL_BATTERY_THRESHOLD = 20.0  # % : strictement inférieur => critique
LOW_BATTERY_THRESHOLD = 40.0  # % : [20, 40[ => faible

LEVEL_CRITICAL = "critical"
LEVEL_LOW = "low"
LEVEL_OK = "ok"
LEVEL_UNKNOWN = "unknown"
BATTERY_LEVELS = (LEVEL_CRITICAL, LEVEL_LOW, LEVEL_OK, LEVEL_UNKNOWN)

STATUS_AVAILABLE = "available"
STATUS_RESERVED = "reserved"
STATUS_DISABLED = "disabled"
VEHICLE_STATUSES = (STATUS_AVAILABLE, STATUS_RESERVED, STATUS_DISABLED)

# Couleurs indicatives imposées par le cahier des charges (§5.3).
LEVEL_COLORS = {
    LEVEL_CRITICAL: "#d62728",  # rouge
    LEVEL_LOW: "#ff7f0e",  # orange
    LEVEL_OK: "#2ca02c",  # vert
    LEVEL_UNKNOWN: "#7f7f7f",  # gris
}
LEVEL_LABELS = {
    LEVEL_CRITICAL: "Critique (< 20 %)",
    LEVEL_LOW: "Faible (20–40 %)",
    LEVEL_OK: "Correct (≥ 40 %)",
    LEVEL_UNKNOWN: "Inconnu",
}


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def battery_level(battery_pct: float | None) -> str:
    """Classe un pourcentage de batterie selon les seuils du cahier des charges."""
    if _is_missing(battery_pct):
        return LEVEL_UNKNOWN
    if battery_pct < CRITICAL_BATTERY_THRESHOLD:
        return LEVEL_CRITICAL
    if battery_pct < LOW_BATTERY_THRESHOLD:
        return LEVEL_LOW
    return LEVEL_OK


def vehicle_status(is_disabled: bool, is_reserved: bool) -> str:
    """Statut unique d'un véhicule. La désactivation prime sur la réservation."""
    if is_disabled:
        return STATUS_DISABLED
    if is_reserved:
        return STATUS_RESERVED
    return STATUS_AVAILABLE


def is_available(is_disabled: bool, is_reserved: bool) -> bool:
    """Règle de disponibilité simplifiée : ni désactivé, ni réservé."""
    return not is_disabled and not is_reserved
