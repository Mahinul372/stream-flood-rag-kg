-- 004_gold.sql
-- Feature-ready / serving / evaluation objects.
-- Synthetic unit-test rows are excluded from every gold view below.
-- Prediction tables exist so the experiment, IF the historical-data gate
-- passes, has a leakage-safe home; their existence claims no model or result.

BEGIN;

-- Latest accepted observation per station (live/replay/backfill, not synthetic).
CREATE OR REPLACE VIEW gold.station_latest_observation AS
SELECT DISTINCT ON (o.station_id)
    o.station_id,
    s.station_name,
    s.river_name,
    s.district,
    s.upazila,
    s.latitude,
    s.longitude,
    o.observed_at,
    o.water_level_m,
    o.datum,
    o.danger_level_m_at_observation,
    o.above_danger_level,
    CASE WHEN o.water_level_m IS NULL
              OR o.danger_level_m_at_observation IS NULL
              OR o.danger_level_datum IS DISTINCT FROM o.datum
         THEN NULL
         ELSE o.danger_level_m_at_observation - o.water_level_m
    END AS margin_to_danger_m,
    o.ingestion_mode,
    o.quality_flag,
    o.source_id,
    o.source_record_id
FROM silver.river_observations o
JOIN silver.stations s ON s.station_id = o.station_id
WHERE o.quality_flag <> 'quarantined'
  AND o.ingestion_mode <> 'synthetic_test'
ORDER BY o.station_id, o.observed_at DESC, o.ingested_at DESC;

-- Daily station summary (dbt incremental model populates this table).
CREATE TABLE IF NOT EXISTS gold.station_daily_summary (
    station_id          text NOT NULL REFERENCES silver.stations (station_id),
    summary_date        date NOT NULL,       -- UTC date of observed_at; revisit once TZ confirmed
    datum               text NOT NULL CHECK (datum IN ('mMSL', 'mPWD', 'unknown')),
    observation_count   integer NOT NULL CHECK (observation_count >= 0),
    missing_count       integer NOT NULL CHECK (missing_count >= 0),
    min_water_level_m   numeric(8, 3),
    max_water_level_m   numeric(8, 3),
    mean_water_level_m  numeric(8, 3),
    max_exceedance_m    numeric(8, 3),       -- max(level - contemporaneous danger level)
    any_above_danger    boolean,
    rainfall_accumulation_mm numeric(12, 4)
        CHECK (rainfall_accumulation_mm IS NULL OR rainfall_accumulation_mm >= 0),
    rainfall_matching_method text,
    computed_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (station_id, summary_date, datum),
    CHECK (min_water_level_m IS NULL OR max_water_level_m IS NULL
           OR min_water_level_m <= max_water_level_m),
    CHECK (missing_count <= observation_count)
);

-- Feature-ready station observations with leakage guards:
-- * rainfall antecedents only count rows available_at <= issue time;
-- * the 24h label is filled ONLY on an exact t+24h observation with a
--   same-datum danger level. No tolerance is guessed: cadence/timezone are
--   unverified, so the label stays NULL until real history justifies one.
CREATE OR REPLACE VIEW gold.feature_ready_station_observations AS
SELECT
    o.observation_id,
    o.station_id,
    o.observed_at AS issue_at,
    o.water_level_m,
    o.datum,
    o.danger_level_m_at_observation,
    CASE WHEN o.water_level_m IS NULL
              OR o.danger_level_m_at_observation IS NULL
              OR o.danger_level_datum IS DISTINCT FROM o.datum
         THEN NULL
         ELSE o.danger_level_m_at_observation - o.water_level_m
    END AS margin_to_danger_m,
    o.trend_3h_m,
    o.change_24h_m,
    lag(o.water_level_m) OVER w AS previous_water_level_m,
    lag(o.observed_at)   OVER w AS previous_observed_at,
    rain.rainfall_1d_mm,
    rain.rainfall_3d_mm,
    rain.rainfall_7d_mm,
    label.label_observed_at,
    label.label_24h_danger_exceeded,
    o.ingestion_mode,
    o.timezone_confirmed,
    o.source_id,
    o.source_record_id
FROM silver.river_observations o
LEFT JOIN LATERAL (
    SELECT
        sum(r.accumulation_mm) FILTER
            (WHERE r.period_end > o.observed_at - interval '1 day')  AS rainfall_1d_mm,
        sum(r.accumulation_mm) FILTER
            (WHERE r.period_end > o.observed_at - interval '3 days') AS rainfall_3d_mm,
        sum(r.accumulation_mm) FILTER
            (WHERE r.period_end > o.observed_at - interval '7 days') AS rainfall_7d_mm
    FROM silver.rainfall_observations r
    WHERE r.station_id = o.station_id
      AND r.period_end <= o.observed_at
      AND r.available_at IS NOT NULL
      AND r.available_at <= o.observed_at   -- latency/leakage guard
      AND r.ingestion_mode <> 'synthetic_test'
) rain ON true
LEFT JOIN LATERAL (
    SELECT f.observed_at AS label_observed_at,
           f.above_danger_level AS label_24h_danger_exceeded
    FROM silver.river_observations f
    WHERE f.station_id = o.station_id
      AND f.observed_at = o.observed_at + interval '24 hours'
      AND f.quality_flag <> 'quarantined'
      AND f.ingestion_mode = o.ingestion_mode
    LIMIT 1
) label ON true
WHERE o.quality_flag <> 'quarantined'
  AND o.ingestion_mode <> 'synthetic_test'
WINDOW w AS (PARTITION BY o.station_id, o.datum ORDER BY o.observed_at);

-- ------------------------------------------------------------- document chunks
-- Embedding dimension 384 is a placeholder design choice for a CPU-lightweight
-- model; it must be reconciled with the model actually selected (changing it
-- is a migration, not a config tweak). Embedding stays NULL until then.
CREATE TABLE IF NOT EXISTS gold.document_chunks (
    chunk_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    report_id         uuid NOT NULL REFERENCES silver.flood_reports (report_id),
    chunk_index       integer NOT NULL CHECK (chunk_index >= 0),
    chunk_text        text NOT NULL CHECK (char_length(chunk_text) > 0),
    content_hash      text NOT NULL CHECK (char_length(content_hash) >= 32),
    token_count       integer CHECK (token_count IS NULL OR token_count > 0),
    embedding         vector(384),
    embedding_model   text,
    embedding_model_version text,
    embedded_at       timestamptz,
    CHECK ((embedding IS NULL) = (embedding_model IS NULL)),
    CHECK (embedding IS NULL OR embedded_at IS NOT NULL),
    -- Citation metadata is denormalised so an answer can cite without a join
    -- and can never cite a chunk whose provenance was lost.
    citation_title    text NOT NULL,
    citation_source_org text NOT NULL,
    citation_published_at timestamptz,
    citation_url      text,
    citation_original_url text,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_chunks_position
    ON gold.document_chunks (report_id, chunk_index, content_hash);

-- ---------------------------------------------------------------- predictions
CREATE TABLE IF NOT EXISTS gold.prediction_runs (
    run_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    model_name        text NOT NULL,
    model_version     text NOT NULL,
    task              text NOT NULL DEFAULT 'danger_level_exceeded_24h'
        CHECK (task IN ('danger_level_exceeded_24h')),
    training_window_start timestamptz,
    training_window_end   timestamptz,
    evaluation_split  text
        CHECK (evaluation_split IS NULL OR evaluation_split IN
               ('chronological', 'chronological_station_aware')),
    -- Random row splitting is prohibited by the audit; there is no such value.
    data_mode         text NOT NULL
        CHECK (data_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                             'synthetic_test')),
    gate_evidence_ref text,                  -- link to go/redesign decision record
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (training_window_end IS NULL OR training_window_start IS NULL
           OR training_window_end > training_window_start)
);

CREATE TABLE IF NOT EXISTS gold.predictions (
    prediction_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id            uuid NOT NULL REFERENCES gold.prediction_runs (run_id),
    station_id        text NOT NULL REFERENCES silver.stations (station_id),
    issue_at          timestamptz NOT NULL,
    target_at         timestamptz NOT NULL,
    CHECK (target_at = issue_at + interval '24 hours'),
    feature_cutoff_at timestamptz NOT NULL,
    CHECK (feature_cutoff_at <= issue_at),   -- no future information
    probability_danger_exceeded numeric(6, 5)
        CHECK (probability_danger_exceeded IS NULL
               OR (probability_danger_exceeded >= 0
                   AND probability_danger_exceeded <= 1)),
    predicted_label   boolean,
    actual_label      boolean,               -- filled only from real t+24h observation
    actual_observed_at timestamptz,
    CHECK (actual_label IS NULL OR actual_observed_at IS NOT NULL),
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_predictions_run_station_issue
    ON gold.predictions (run_id, station_id, issue_at);

-- -------------------------------------------------------------- RAG evaluation
CREATE TABLE IF NOT EXISTS gold.rag_evaluation_runs (
    evaluation_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    benchmark_version text NOT NULL,
    configuration     text NOT NULL
        CHECK (configuration IN ('vector_rag', 'vector_rag_sql',
                                 'vector_rag_kg', 'hybrid_graph_rag')),
    embedding_model   text,
    generation_model  text,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE IF NOT EXISTS gold.rag_evaluation_results (
    result_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    evaluation_run_id uuid NOT NULL
        REFERENCES gold.rag_evaluation_runs (evaluation_run_id),
    question_id       text NOT NULL,         -- id in the fixed benchmark set
    question_text     text NOT NULL,
    answer_text       text,
    answered          boolean NOT NULL,      -- false = explicit insufficient-evidence reply
    citations         jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(citations) = 'array'),
    CHECK (NOT answered OR jsonb_array_length(citations) > 0),
    retrieved_chunk_ids uuid[] NOT NULL DEFAULT '{}',
    factual_accuracy_score numeric(5, 4)
        CHECK (factual_accuracy_score IS NULL
               OR (factual_accuracy_score >= 0 AND factual_accuracy_score <= 1)),
    citation_support_score numeric(5, 4)
        CHECK (citation_support_score IS NULL
               OR (citation_support_score >= 0 AND citation_support_score <= 1)),
    evaluator         text,
    evaluated_at      timestamptz,
    CHECK ((factual_accuracy_score IS NULL AND citation_support_score IS NULL)
           OR (evaluator IS NOT NULL AND evaluated_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_results_run_question
    ON gold.rag_evaluation_results (evaluation_run_id, question_id);

COMMIT;
