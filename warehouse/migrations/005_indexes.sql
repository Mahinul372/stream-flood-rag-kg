-- 005_indexes.sql
-- Spatial (GiST), vector (HNSW), temporal and lookup indexes.
-- HNSW requires pgvector >= 0.5; if the deployment ships an older pgvector,
-- replace the HNSW index with IVFFlat (lists tuned to corpus size) and record
-- the change. Cosine distance matches normalised text embeddings.

BEGIN;

-- Spatial
CREATE INDEX IF NOT EXISTS ix_stations_geom_gist
    ON silver.stations USING gist (geom) WHERE geom IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_rainfall_grid_geom_gist
    ON silver.rainfall_observations USING gist (grid_geom)
    WHERE grid_geom IS NOT NULL;

-- Vector search over document chunks (only embedded rows are indexed)
CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_hnsw
    ON gold.document_chunks USING hnsw (embedding vector_cosine_ops)
    WHERE embedding IS NOT NULL;

-- Temporal / station lookups
CREATE INDEX IF NOT EXISTS ix_river_obs_station_time
    ON silver.river_observations (station_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS ix_river_obs_time
    ON silver.river_observations (observed_at DESC)
    WHERE quality_flag <> 'quarantined'
      AND ingestion_mode <> 'synthetic_test';
CREATE INDEX IF NOT EXISTS ix_rainfall_station_period
    ON silver.rainfall_observations (station_id, period_end DESC)
    WHERE station_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_rainfall_available_at
    ON silver.rainfall_observations (available_at)
    WHERE available_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_danger_level_station_effective
    ON silver.danger_level_history (station_id, effective_from DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS ix_reports_published_at
    ON silver.flood_reports (published_at DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS ix_reports_jamuna_relevance
    ON silver.flood_reports (jamuna_relevance, published_at DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS ix_predictions_station_target
    ON gold.predictions (station_id, target_at DESC);
CREATE INDEX IF NOT EXISTS ix_rag_results_run
    ON gold.rag_evaluation_results (evaluation_run_id);

-- Text search support for report screening (derived Jamuna relevance)
CREATE INDEX IF NOT EXISTS ix_reports_title_trgm
    ON silver.flood_reports USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_chunks_text_trgm
    ON gold.document_chunks USING gin (chunk_text gin_trgm_ops);

-- Bronze processing queues
CREATE INDEX IF NOT EXISTS ix_bronze_river_pending
    ON bronze.river_observations_raw (ingested_at)
    WHERE processing_status = 'pending';
CREATE INDEX IF NOT EXISTS ix_bronze_rainfall_pending
    ON bronze.rainfall_raw (ingested_at) WHERE processing_status = 'pending';
CREATE INDEX IF NOT EXISTS ix_bronze_reports_pending
    ON bronze.flood_reports_raw (ingested_at) WHERE processing_status = 'pending';

COMMIT;
