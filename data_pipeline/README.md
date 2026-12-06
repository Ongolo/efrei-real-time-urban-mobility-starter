# Data Pipeline

```bash
python -m data_pipeline.run --once    # une collecte
python -m data_pipeline.run           # boucle toutes les INGESTION_INTERVAL_SECONDS + métriques :9100
```

`extract.py` (clients du starter + reprises) → `transform.py` (validation, normalisation, agrégats) → `load_postgres.py` (état courant, agrégats, météo, journal) et `load_cassandra.py` (snapshots RF=3). Règles détaillées : [docs/data.md](../docs/data.md).
