#!/usr/bin/env python3
"""Load corpus evidence chunks into gold.evidence_chunks (pgvector).

Embeddings are the deterministic 384-d hashing embedder from
rag.embeddings: a lexical vector index proving the pgvector
storage/query path. It is NOT a semantic embedding model and is not
the retriever behind the reported RAG benchmark (sparse BM25).
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rag.embeddings import DeterministicTestEmbedder  # noqa: E402
from rag.severn import load_vector_evidence  # noqa: E402

MODEL = "deterministic-hashing-384 (lexical, non-semantic)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default="Which station is upstream of Bewdley?")
    args = ap.parse_args()
    import psycopg
    conn = psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
        user=os.environ.get("POSTGRES_USER", "flood_rag"),
        password=os.environ["POSTGRES_PASSWORD"])
    conn.execute((ROOT / "warehouse/migrations/007_pgvector_evidence_chunks.sql")
                 .read_text(encoding="utf-8"))
    evidence = load_vector_evidence()
    embedder = DeterministicTestEmbedder(dimension=384)
    vectors = embedder.embed([e.text for e in evidence])
    for item, vector in zip(evidence, vectors):
        conn.execute(
            """INSERT INTO gold.evidence_chunks(evidence_id,document_id,title,
                 source,published_date,url,rights,chunk_text,content_hash,
                 embedding,embedding_model)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s)
               ON CONFLICT(evidence_id) DO UPDATE SET
                 chunk_text=EXCLUDED.chunk_text,
                 content_hash=EXCLUDED.content_hash,
                 embedding=EXCLUDED.embedding,
                 embedding_model=EXCLUDED.embedding_model,
                 embedded_at=now()""",
            (item.evidence_id, item.metadata.get("document_id", ""),
             item.title, item.source, item.date, item.url,
             item.metadata.get("rights"), item.text,
             hashlib.sha256(item.text.encode()).hexdigest(),
             "[" + ",".join(f"{v:.8f}" for v in vector) + "]", MODEL))
    conn.commit()
    count = conn.execute("SELECT count(*) FROM gold.evidence_chunks").fetchone()[0]
    qv = embedder.embed([args.query])[0]
    rows = conn.execute(
        """SELECT evidence_id,title,1-(embedding <=> %s::vector) AS cosine
           FROM gold.evidence_chunks ORDER BY embedding <=> %s::vector LIMIT 5""",
        ("[" + ",".join(f"{v:.8f}" for v in qv) + "]",) * 2).fetchall()
    print(json.dumps({"loaded": len(evidence), "table_rows": count,
                      "embedding_model": MODEL, "query": args.query,
                      "top5": [{"evidence_id": r[0], "title": r[1],
                                "cosine": round(float(r[2]), 4)} for r in rows]}))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
