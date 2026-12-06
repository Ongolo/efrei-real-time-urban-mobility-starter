# Backend – FastAPI

API REST documentée automatiquement : `/docs` (Swagger) et `/redoc`.

```bash
uvicorn backend.app.main:app --reload        # nécessite POSTGRES_* ou DATABASE_URL
```

| Méthode | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | état détaillé (base, Cassandra, version, dernière ingestion) ; 503 si PostgreSQL est injoignable |
| GET | `/api/health/live`, `/api/health/ready` | sondes Kubernetes de vivacité / disponibilité |
| GET | `/api/vehicles` | véhicules courants filtrés et paginés, triés par batterie croissante |
| GET | `/api/vehicles/critical` | véhicules dont la batterie est < 20 % |
| GET | `/api/vehicles/{bike_id}` | fiche d'un véhicule |
| GET | `/api/vehicles/{bike_id}/history?day=` | historique détaillé lu dans Cassandra |
| GET | `/api/vehicle-types` | types de véhicules présents |
| GET | `/api/kpis` | total, disponibles, critiques, désactivés, réservés, batterie et autonomie moyennes |
| GET | `/api/stats/battery-distribution`, `/range-distribution` | histogrammes (pas configurable) |
| GET | `/api/stats/status-distribution`, `/battery-levels`, `/vehicle-types` | répartitions |
| GET | `/api/stats/history?start=&end=` | évolution batterie moyenne / véhicules critiques |
| GET | `/api/weather/latest`, `/api/ingestion/latest` | météo et dernière collecte |
| GET | `/metrics` | métriques Prometheus |

Filtres communs (`/api/vehicles`, `/api/kpis`, `/api/stats/*`) : `min_battery`, `max_battery` (%), `min_range_km`, `max_range_km`, `available` (true/false), `status` (available/reserved/disabled), `vehicle_type`, `battery_level` (critical/low/ok/unknown). Les incohérences (min > max, valeur inconnue) renvoient une erreur 422 explicite.
