-- Extensions for the flood warehouse: geospatial (PostGIS) and
-- vector similarity for Hybrid Graph-RAG retrieval (pgvector).
-- Runs once on first PostgreSQL initialisation via
-- /docker-entrypoint-initdb.d. Schema objects belong to the warehouse
-- migrations/dbt models, not to this bootstrap file.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;
