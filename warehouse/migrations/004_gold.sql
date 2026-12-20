-- 004_gold.sql
-- Feature-ready / serving / evaluation objects (River Severn).
-- Synthetic unit-test rows are excluded from every gold view below.
-- Prediction task: next-water-day bankfull/QMED exceedance on the
-- non-tidal Montford to Haw Bridge reach. Prediction tables exist so
-- evaluated runs have a leakage-safe home; their existence claims no
-- model or result (metrics are supplied separately; see REPORT.md).

BEGIN;

-- Latest accepted observation per station (live/replay/backfill, not synthetic).
CREATE OR REPLACE VIEW gold.station_latest_observation AS
SELECT DISTINCT ON (o.station_id)
    o.station_id,
    s.station_name,
    s.river_name,
    s.catchment,
    s.flood_area_id,
    s.flood_area_name,
    s.is_tidal,
    s.in_prediction_scope,
    s.latitude,
    s.longitude,
    o.observed_at,
    o.water_day,
    o.flow_m3s,
    o.water_level_m,
    o.datum,
    o.bankfull_flow_m3s_at_observation,
    o.qmed_flow_m3s_at_observation,
    o.q05_flow_m3s_at_observation,
    o.above_bankfull,
    o.above_qmed,
    CASE WHEN o.flow_m3s IS NULL
              OR o.bankfull_flow_m3s_at_observation IS NULL
         THEN NULL
         ELSE o.bankfull_flow_m3s_at_observation - o.flow_m3s
    END AS margin_to_bankfull_m3s,
    o.ingestion_mode,
    o.quality_flag,
    o.source_id,
    o.source_record_id
FROM silver.river_observations o
JOIN silver.stations s ON s.station_id = o.station_id
WHERE o.quality_flag <> 'quarantined'
  AND o.ingestion_mode <> 'synthetic_test'
ORDER BY o.station_id, o.observed_at DESC, o.ingested_at DESC;

-- Daily (water-day) station summary; dbt incremental model populates it.
CREATE TABLE IF NOT EXISTS gold.station_daily_summary (
    station_id          text NOT NULL REFERENCES silver.stations (station_id),
    water_day           date NOT NULL,       -- source-defined day label
    observation_count   integer NOT NULL CHECK (observation_count >= 0),
    missing_count       integer NOT NULL CHECK (missing_count >= 0),
    min_flow_m3s        numeric(10, 3),
    max_flow_m3s        numeric(10, 3),
    mean_flow_m3s       numeric(10, 3),
    max_water_level_m   numeric(8, 3),
    bankfull_flow_m3s   numeric(10, 3),
    qmed_flow_m3s       numeric(10, 3),
    any_above_bankfull  boolean,
    any_above_qmed      boolean,
    rainfall_accumulation_mm numeric(12, 4)
        CHECK (rainfall_accumulation_mm IS NULL OR rainfall_accumulation_mm >= 0),
    rainfall_matching_method text,
    computed_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (station_id, water_day),
    CHECK (min_flow_m3s IS NULL OR max_flow_m3s IS NULL
           OR min_flow_m3s <= max_flow_m3s),
    CHECK (missing_count <= observation_count)
);

-- Feature-ready station observations with leakage guards:
-- * rainfall antecedents only count rows available_at <= issue time;
-- * next-water-day labels aggregate the following water day at the
--   same station/mode: label is true if any observation that day is at
--   or above the threshold in force, NULL if that day has no usable
--   flow/threshold pair. No tolerance is guessed.
-- * tidal stations are flagged in_prediction_scope = false and must
--   be excluded from prediction training/evaluation.
CREATE OR REPLACE VIEW gold.feature_ready_station_observations AS
SELECT
    o.observation_id,
    o.station_id,
    s.in_prediction_scope,
    o.observed_at AS issue_at,
    o.water_day AS issue_water_day,
    o.flow_m3s,
    o.water_level_m,
    o.datum,
    o.bankfull_flow_m3s_at_observation,
    o.qmed_flow_m3s_at_observation,
    o.q05_flow_m3s_at_observation,
    CASE WHEN o.flow_m3s IS NULL
              OR o.bankfull_flow_m3s_at_observation IS NULL
         THEN NULL
         ELSE o.bankfull_flow_m3s_at_observation - o.flow_m3s
    END AS margin_to_bankfull_m3s,
    CASE WHEN o.flow_m3s IS NULL
              OR o.bankfull_flow_m3s_at_observation IS NULL
              OR o.bankfull_flow_m3s_at_observation <= 0
         THEN NULL
         ELSE o.flow_m3s / o.bankfull_flow_m3s_at_observation
    END AS flow_to_bankfull_ratio,
    lag(o.flow_m3s) OVER w AS previous_flow_m3s,
    lag(o.water_level_m) OVER w AS previous_water_level_m,
    lag(o.observed_at) OVER w AS previous_observed_at,
    rain.rainfall_1d_mm,
    rain.rainfall_3d_mm,
    rain.rainfall_7d_mm,
    label.label_water_day,
    label.label_next_water_day_bankfull_exceeded,
    label.label_next_water_day_qmed_exceeded,
    o.ingestion_mode,
    o.timezone_confirmed,
    o.source_id,
    o.source_record_id
FROM silver.river_observations o
JOIN silver.stations s ON s.station_id = o.station_id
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
    SELECT (o.water_day + 1) AS label_water_day,
           bool_or(f.above_bankfull) AS label_next_water_day_bankfull_exceeded,
           bool_or(f.above_qmed) AS label_next_water_day_qmed_exceeded
    FROM silver.river_observations f
    WHERE f.station_id = o.station_id
      AND o.water_day IS NOT NULL
      AND f.water_day = o.water_day + 1
      AND f.quality_flag <> 'quarantined'
      AND f.ingestion_mode = o.ingestion_mode
) label ON true
WHERE o.quality_flag <> 'quarantined'
  AND o.ingestion_mode <> 'synthetic_test'
WINDOW w AS (PARTITION BY o.station_id ORDER BY o.observed_at);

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
    task              text NOT NULL
        DEFAULT 'next_water_day_bankfull_exceedance'
        CHECK (task IN ('next_water_day_bankfull_exceedance',
                        'next_water_day_qmed_exceedance')),
    training_window_start timestamptz,
    training_window_end   timestamptz,
    evaluation_split  text
        CHECK (evaluation_split IS NULL OR evaluation_split IN
               ('chronological', 'chronological_station_aware')),
    -- Random row splitting is prohibited; there is no such value.
    data_mode         text NOT NULL
        CHECK (data_mode IN ('live', 'delayed', 'historical_replay', 'historical_backfill',
                             'synthetic_test')),
    gate_evidence_ref text,                  -- link to evaluation decision record
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (training_window_end IS NULL OR training_window_start IS NULL
           OR training_window_end > training_window_start)
);

CREATE TABLE IF NOT EXISTS gold.predictions (
    prediction_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id            uuid NOT NULL REFERENCES gold.prediction_runs (run_id),
    station_id        text NOT NULL REFERENCES silver.stations (station_id),
    issue_at          timestamptz NOT NULL,
    issue_water_day   date,
    target_water_day  date NOT NULL,         -- the next water day being predicted
    CHECK (issue_water_day IS NULL OR target_water_day = issue_water_day + 1),
    feature_cutoff_at timestamptz NOT NULL,
    CHECK (feature_cutoff_at <= issue_at),   -- no future information
    probability_exceedance numeric(6, 5)
        CHECK (probability_exceedance IS NULL
               OR (probability_exceedance >= 0
                   AND probability_exceedance <= 1)),
    predicted_label   boolean,
    actual_label      boolean,               -- filled only from real next-day observations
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
