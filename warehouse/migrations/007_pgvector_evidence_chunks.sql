-- 007_pgvector_evidence_chunks.sql
-- Corpus evidence chunks with pgvector embeddings. The committed
-- loader (scripts/load_pgvector_evidence.py) uses a deterministic
-- 384-dimension hashing embedder: a lexical vector index that proves
-- the pgvector storage/query path, explicitly NOT a semantic
-- embedding model and not used for the reported RAG benchmark
-- (which uses sparse BM25; see results/rag/README.md).

BEGIN;

CREATE TABLE IF NOT EXISTS gold.evidence_chunks (
    evidence_id     text PRIMARY KEY,
    document_id     text NOT NULL,
    title           text NOT NULL,
    source          text NOT NULL,
    published_date  date,
    url             text,
    rights          text,
    chunk_text      text NOT NULL CHECK (char_length(chunk_text) > 0),
    content_hash    text NOT NULL CHECK (char_length(content_hash) >= 32),
    embedding       vector(384) NOT NULL,
    embedding_model text NOT NULL,
    embedded_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_evidence_chunks_embedding_hnsw
    ON gold.evidence_chunks USING hnsw (embedding vector_cosine_ops);

COMMIT;
