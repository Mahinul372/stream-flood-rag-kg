-- 001_extensions_schemas.sql
-- PostgreSQL + PostGIS + pgvector foundation.
-- Static artifact only: PostgreSQL/Docker are unavailable in the audit VM
-- (see DATA_AUDIT.md section 8), so this has not been executed here.
-- No station seed data, coordinates, history, or labels are inserted anywhere
-- in these migrations: FFWC coordinates/history/timezone/licence are gated.

BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;      -- pgvector
CREATE EXTENSION IF NOT EXISTS pgcrypto;    -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS pg_trgm;     -- report title/text search

CREATE SCHEMA IF NOT EXISTS bronze;  -- raw payloads + provenance, append-only
CREATE SCHEMA IF NOT EXISTS silver;  -- cleaned, constrained observations
CREATE SCHEMA IF NOT EXISTS gold;    -- feature-ready / serving / evaluation

COMMENT ON SCHEMA bronze IS 'Raw source payloads with provenance. Append-only; never edited in place.';
COMMENT ON SCHEMA silver IS 'Cleaned observations with validity constraints. Missing stays NULL, never zero.';
COMMENT ON SCHEMA gold IS 'Feature-ready views/tables, document chunks, predictions, RAG evaluation.';

COMMIT;
