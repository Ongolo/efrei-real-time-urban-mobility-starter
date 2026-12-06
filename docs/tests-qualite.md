# Tests, couverture et Quality Gate

## Lancer les tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m pytest --cov --cov-report=term --cov-report=xml:coverage.xml --junitxml=reports/junit.xml
```

`.coveragerc` fixe le périmètre mesuré, active la couverture des branches, écrit des chemins relatifs (lisibles par SonarQube) et fait échouer pytest sous 80 % (`fail_under = 80`).

## Ce qui est testé

| Fichier | Périmètre |
|---|---|
| `tests/test_transform.py` | conversions batterie/autonomie/dates/booléens, emprise géographique, doublons, rapport qualité, agrégats, météo |
| `tests/test_rules_and_settings.py` | seuils 20 % / 40 %, statuts, règle de disponibilité, lecture de la configuration |
| `tests/test_extract.py` | reprise exponentielle, abandon après N tentatives, erreurs non prévues non masquées |
| `tests/test_loaders.py` | remplacement transactionnel PostgreSQL (SQLite en mémoire), rendu du schéma Cassandra (RF, DC), écritures concurrentes, échecs, état des nœuds |
| `tests/test_run.py` | orchestration : succès, source Dott/Open-Meteo/Cassandra/PostgreSQL en panne, boucle, point d'entrée |
| `tests/test_api.py` | tous les endpoints : filtres et validation (422), cas d'usage < 20 %, 404, distributions, historique, health checks (503 si la base est injoignable), `/metrics`, OpenAPI |
| `tests/test_frontend.py` | construction des filtres, couleurs, formats, client HTTP et gestion d'erreurs |
| `tests/test_frontend_app.py` | rendu du dashboard Streamlit avec `AppTest` : KPI, filtre « < 20 % », actualisation, API en panne, flotte vide |
| `tests/test_dott_api.py`, `test_weather_api.py`, `test_starter_clients.py` | clients du starter kit et programme de démonstration |

Résultat de référence (commit de livraison) : **124 tests, couverture ≈ 98 % (lignes + branches)**.

## Périmètre exclu de la couverture

Aucun fichier n'est exclu. Seules deux fonctions portent `# pragma: no cover` parce qu'elles ouvrent une connexion à un cluster Cassandra réel, impossible à exécuter dans un test unitaire :

- `data_pipeline/load_cassandra.py::connect`
- `backend/app/dependencies.py::get_cassandra`

Elles sont vérifiées sur le cluster Kubernetes : statut `cassandra: ok` dans `/api/health`, métrique `mobility_cassandra_node_up` et scripts de cohérence. Le bloc `if __name__ == "__main__"` est également ignoré.

## SonarQube

`sonar-project.properties` déclare les sources (`data_pipeline, backend, frontend, mobility_core, starter`), les tests, le rapport `coverage.xml` et le rapport JUnit produits **par la même exécution Jenkins**. La version analysée est le tag d'image (`BUILD-COMMIT`) et la révision Git est transmise (`sonar.scm.revision`), ce qui relie le rapport au code analysé.

### Quality Gate « EFREI-CICD »

Créé par `ci/sonarqube/setup_quality_gate.sh` (API Web SonarQube, token lu dans l'environnement) :

| Condition (code global) | Seuil d'échec |
|---|---|
| Couverture | < 80 % |
| Lignes dupliquées | > 3 % |
| Note de fiabilité (bugs) | pire que A |
| Note de sécurité (vulnérabilités) | pire que A |
| Note de maintenabilité (code smells) | pire que A |
| Security hotspots revus | < 100 % |
| Couverture / duplication du nouveau code | < 80 % / > 3 % |

Dans Jenkins, l'étape `Quality Gate` appelle `waitForQualityGate abortPipeline: true` : si le statut n'est pas **Passed**, le pipeline s'arrête avant toute construction ou publication d'image.

Les security hotspots signalés par SonarQube doivent être revus (marqués « Safe » ou corrigés) dans l'interface pour satisfaire la condition « hotspots revus ».
