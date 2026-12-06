# Données : collecte, transformations et stockage

## Sources

| Source | Flux utilisé | Champs exploités |
|---|---|---|
| Dott GBFS Paris | `gbfs.json` → `free_bike_status` (`data.bikes`) | `bike_id`, `vehicle_type_id`, `lat`, `lon`, `current_fuel_percent`, `current_range_meters`, `is_disabled`, `is_reserved`, `last_reported` |
| Open-Meteo | `/v1/forecast?current=…&timezone=Europe/Paris` | `temperature_2m`, `relative_humidity_2m`, `precipitation`, `wind_speed_10m`, `time` |

### Structure réelle constatée (vérification du 06/12/2026)

Les deux API ont été interrogées et le code `extract` + `transform` du projet a été exécuté sur leurs réponses, dans l'image `python:3.13-slim` :

| Constat | Valeur observée | Conséquence |
|---|---|---|
| Version GBFS, TTL | 2.3, 300 s | collecte toutes les 120 s suffisante |
| Véhicules dans `free_bike_status` | 5 225, tous les champs présents, aucun doublon, aucun hors emprise | rapport qualité : 0 rejet |
| `current_fuel_percent` | fraction 0,09 → 1 | × 100 : batterie 9 → 100 %, moyenne 53,2 % |
| `current_range_meters` | 2 400 → 77 330 m | autonomie 2,4 → 77,3 km, moyenne 39,0 km |
| `last_reported` | epoch en secondes | converti en UTC |
| `vehicle_type_id` | une seule valeur, `dott_bicycle` (vélo à assistance électrique, `vehicle_types`) | le filtre « type » n'a qu'une option tant que Dott ne publie pas d'autre type |
| `is_disabled` / `is_reserved` | `false` pour 100 % des véhicules | Dott ne publie pas les véhicules désactivés/réservés dans son flux public (facultatif en GBFS) : le KPI « disponibles » est égal au total. La règle reste appliquée et testée, elle produira des valeurs différentes si le flux en contient |
| Open-Meteo `current.time` | heure locale sans offset (`2026-12-07T00:15`, `timezone=Europe/Paris`) | convertie en `2026-12-06 23:15 UTC` |

Les flux `station_information` / `station_status` de Dott décrivent des points virtuels : ils ne sont pas interprétés comme des stations physiques (cf. README du starter kit). `data/sample.json` est un jeu fictif qui n'est utilisé nulle part dans la solution.

## Collecte périodique et gestion des erreurs

- Le Deployment `pipeline` exécute une collecte toutes les `INGESTION_INTERVAL_SECONDS` (120 s par défaut). `python -m data_pipeline.run --once` lance une collecte unique.
- Chaque appel HTTP est retenté `INGESTION_MAX_RETRIES` fois avec une attente exponentielle (2 s, 4 s…). Les erreurs réseau, codes HTTP ≥ 400, JSON invalides et structures inattendues lèvent `GBFSError` / `WeatherAPIError`.
- Politique par composant (journalisée dans `ingestion_runs`) :

| Situation | Statut | Effet |
|---|---|---|
| Tout fonctionne | `success` | état courant remplacé, agrégat, météo, snapshot Cassandra |
| Dott indisponible | `failed` | **aucune donnée écrasée** : l'état précédent reste servi |
| Open-Meteo indisponible | `partial` | véhicules chargés, pas de ligne météo |
| Cassandra indisponible | `partial` | PostgreSQL chargé, reconnexion à la collecte suivante |
| PostgreSQL indisponible | `failed` | rien n'est publié |

## Transformations (data_pipeline/transform.py)

| Règle | Détail |
|---|---|
| Identifiant | `bike_id` vide/absent → ligne rejetée (`missing_id`) |
| Doublons | même `bike_id` → on garde la remontée la plus récente (`last_reported`) |
| Coordonnées | numériques et dans l'emprise Paris + petite couronne (lat 48,70–49,05 ; lon 2,00–2,65), sinon rejet (`invalid_coordinates`) |
| Batterie | `current_fuel_percent` ∈ [0 ; 1] → × 100 ; ∈ ]1 ; 100] → déjà en % ; autre (négatif, > 100, texte, booléen) → NULL. Arrondi à 0,1 % |
| Autonomie | `current_range_meters` / 1000 → km (arrondi 0,01) ; négatif ou invalide → NULL |
| Booléens | `is_disabled`, `is_reserved` : `true/1/"true"` → vrai ; absent → faux |
| Dates | `last_reported` : epoch secondes ou millisecondes, ou ISO 8601 → UTC ; avant 2015 → NULL |
| Type | `vehicle_type_id` absent → `unknown` |
| Météo | heure locale Open-Meteo convertie en UTC grâce au champ `timezone` |

Un rapport qualité (`raw`, `missing_id`, `duplicates`, `invalid_coordinates`, `missing_battery`, `missing_range`, `kept`) est journalisé à chaque collecte et alimente la métrique `mobility_pipeline_rows_rejected_total{reason}`.

## Règles métier

- **Niveau de batterie** : `critical` < 20 % (rouge), `low` 20 % à < 40 % (orange), `ok` ≥ 40 % (vert), `unknown` si la batterie est absente (gris).
- **Statut** : `disabled` si `is_disabled`, sinon `reserved` si `is_reserved`, sinon `available`.
- **Disponibilité (règle retenue)** : un véhicule est compté « disponible » s'il n'est **ni désactivé ni réservé**. C'est une estimation à partir du flux GBFS, **pas une garantie de disponibilité commerciale** : le flux peut avoir du retard, et un véhicule non désactivé peut être inaccessible sur le terrain.

## Rôle de chaque stockage et stratégie d'alimentation

Il n'y a pas de réplication native PostgreSQL ↔ Cassandra : c'est le pipeline qui écrit explicitement dans les deux bases, à chaque collecte, à partir du même DataFrame validé.

### PostgreSQL : état courant et données relationnelles

| Table | Contenu | Alimentation |
|---|---|---|
| `vehicles_current` | un enregistrement par véhicule présent dans le dernier flux | DELETE + INSERT dans **une transaction** : l'API voit toujours un état complet |
| `fleet_kpi_history` | un agrégat par collecte (total, disponibles, critiques, moyennes) | INSERT ; sert aux courbes d'évolution |
| `weather_observations` | météo de chaque collecte | INSERT |
| `ingestion_runs` | statut, volumes, durée et erreur de chaque exécution | INSERT, même en cas d'échec |

Le schéma est défini en SQLAlchemy Core (`mobility_core/db_schema.py`) et créé au démarrage du pipeline.

### Cassandra : snapshots historiques (database/cassandra/schema.cql)

Modélisation « une table par requête » :

| Table | Clé de partition | Clustering | Requête servie |
|---|---|---|---|
| `fleet_snapshots_by_hour` | `snapshot_hour` | `snapshot_ts DESC, bike_id` | état de toute la flotte à un instant / sur une heure |
| `vehicle_history_by_day` | `(bike_id, snapshot_date)` | `snapshot_ts DESC` | historique d'un véhicule sur une journée (`GET /api/vehicles/{id}/history`) |

Les partitions sont bornées dans le temps (une heure, un jour par véhicule) pour éviter des partitions trop grosses, et un TTL de 30 jours purge l'historique. Les écritures utilisent des requêtes préparées exécutées en parallèle, au niveau `LOCAL_QUORUM` (2 réplicas sur 3).
