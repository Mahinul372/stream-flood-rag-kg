#!/usr/bin/env python3
"""Load corpus evidence chunks into gold.evidence_chunks (pgvector).

Default embedder is semantic: sentence-transformers/all-MiniLM-L6-v2
(384-d, matching the pgvector column) via fastembed/ONNX on CPU
(``rag.embeddings.FastEmbedEmbedder``; ``pip install fastembed``, model
downloads once into the fastembed cache).  ``--embedder hashing``
restores the deterministic 384-d hashing embedder: a lexical vector
index proving the pgvector storage/query path, explicitly NOT semantic
and only a fallback when fastembed/the model is unavailable -- the
``embedding_model`` column always records which one actually ran, so
the index is never mislabelled.  The reported RAG benchmark compares
BM25 and the same semantic model in memory (scripts/run_rag_benchmark.py).

Connection settings come from the environment, optionally loaded from
``--env-file`` (default ``.env`` when present; values are never
printed).  Existing environment variables win over the file.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rag.embeddings import (  # noqa: E402
    DeterministicTestEmbedder,
    FastEmbedEmbedder,
    SemanticEmbedderUnavailable,
)
from rag.severn import load_vector_evidence  # noqa: E402

HASHING_MODEL = "deterministic-hashing-384 (lexical, non-semantic)"


def load_env_file(path: Path) -> None:
    """Minimal KEY=VALUE loader (no shell sourcing, no value printing)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default="Which station is upstream of Bewdley?")
    ap.add_argument("--embedder", choices=("semantic", "hashing"),
                    default="semantic",
                    help="semantic = MiniLM via fastembed (default); "
                         "hashing = lexical fallback, non-semantic")
    ap.add_argument("--env-file", default=str(ROOT / ".env"),
                    help="KEY=VALUE file for POSTGRES_* (default .env)")
    args = ap.parse_args()
    load_env_file(Path(args.env_file))

    if args.embedder == "semantic":
        try:
            embedder = FastEmbedEmbedder()
        except SemanticEmbedderUnavailable as exc:
            print(f"semantic embedder unavailable: {exc}\n"
                  "Re-run with --embedder hashing for the lexical "
                  "fallback index (labelled non-semantic in the DB).",
                  file=sys.stderr)
            return 2
        model = embedder.label
    else:
        embedder = DeterministicTestEmbedder(dimension=384)
        model = HASHING_MODEL
    if embedder.dimension != 384:
        print(f"embedder dimension {embedder.dimension} != pgvector "
              "column dimension 384", file=sys.stderr)
        return 2

    import psycopg
    conn = psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_HOST_PORT")
                 or os.environ.get("POSTGRES_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
        user=os.environ.get("POSTGRES_USER", "flood_rag"),
        password=os.environ["POSTGRES_PASSWORD"])
    conn.execute((ROOT / "warehouse/migrations/007_pgvector_evidence_chunks.sql")
                 .read_text(encoding="utf-8"))
    evidence = load_vector_evidence()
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
             "[" + ",".join(f"{v:.8f}" for v in vector) + "]", model))
    conn.commit()
    count = conn.execute("SELECT count(*) FROM gold.evidence_chunks").fetchone()[0]
    models = conn.execute(
        "SELECT embedding_model, count(*) FROM gold.evidence_chunks "
        "GROUP BY 1 ORDER BY 1").fetchall()
    qv = embedder.embed([args.query])[0]
    rows = conn.execute(
        """SELECT evidence_id,title,1-(embedding <=> %s::vector) AS cosine
           FROM gold.evidence_chunks ORDER BY embedding <=> %s::vector LIMIT 5""",
        ("[" + ",".join(f"{v:.8f}" for v in qv) + "]",) * 2).fetchall()
    print(json.dumps({"loaded": len(evidence), "table_rows": count,
                      "embedding_model": model,
                      "models_in_table": {m: c for m, c in models},
                      "query": args.query,
                      "top5": [{"evidence_id": r[0], "title": r[1],
                                "cosine": round(float(r[2]), 4)} for r in rows]}))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
