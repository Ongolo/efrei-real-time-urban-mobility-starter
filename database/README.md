# Stockage des données

- PostgreSQL : schéma SQLAlchemy dans `mobility_core/db_schema.py` (créé au démarrage du pipeline).
- Cassandra : `database/cassandra/schema.cql` (keyspace `mobility`, RF=3, tables et clés de partition/clustering expliquées en commentaires).

Rôles, stratégie d'alimentation et modèle de données : [docs/data.md](../docs/data.md) ; réplication et tests de cohérence : [docs/cassandra.md](../docs/cassandra.md).
