-- 001_extensions_schemas.sql
-- PostgreSQL + PostGIS + pgvector foundation for the River Severn
-- flood-intelligence warehouse.
-- Static artifact only: Docker/PostgreSQL are unavailable in the VM
-- (see DATA_AUDIT.md), so this has not been executed there and service
-- integration is unverified. No station seed data is inserted anywhere
-- in these migrations: Severn stations, thresholds and observations
-- enter only from provenanced source records.

BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;      -- pgvector
CREATE EXTENSION IF NOT EXISTS pgcrypto;    -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS pg_trgm;     -- warning/report text search

CREATE SCHEMA IF NOT EXISTS bronze;  -- raw payloads + provenance, append-only
CREATE SCHEMA IF NOT EXISTS silver;  -- cleaned, constrained observations
CREATE SCHEMA IF NOT EXISTS gold;    -- feature-ready / serving / evaluation

COMMENT ON SCHEMA bronze IS 'Raw source payloads with provenance. Append-only; never edited in place.';
COMMENT ON SCHEMA silver IS 'Cleaned observations with validity constraints. Missing stays NULL, never zero.';
COMMENT ON SCHEMA gold IS 'Feature-ready views/tables, document chunks, predictions, RAG evaluation.';

COMMIT;
