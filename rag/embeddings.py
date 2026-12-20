"""Embedding contract, a deterministic test embedder, and a local
semantic embedder.

``DeterministicTestEmbedder`` is a hashing embedder for contract/unit
tests ONLY: it captures token overlap, not semantics, and must never be
used for research retrieval claims.  ``FastEmbedEmbedder`` is the real
semantic option: sentence-transformers/all-MiniLM-L6-v2 (384-d) run
locally via fastembed/ONNX on CPU -- no API, vendor, or key.  It is an
optional dependency (``pip install fastembed``; the model, ~87 MB,
downloads once into the fastembed cache), imported lazily so the rest
of the package stays dependency-free and BM25 remains the offline
fallback when the model is unavailable.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from typing import Protocol, Sequence, runtime_checkable

#: Default semantic model: 384-d, matching the pgvector column in
#: warehouse/migrations/007_pgvector_evidence_chunks.sql.
DEFAULT_SEMANTIC_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_SEMANTIC_DIMENSION = 384

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


@runtime_checkable
class Embedder(Protocol):
    """Contract every embedder must satisfy."""

    @property
    def dimension(self) -> int:
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One finite vector of length ``dimension`` per input text."""
        ...


class DeterministicTestEmbedder:
    """Hashing bag-of-words embedder. TEST/CONTRACT USE ONLY (see module doc)."""

    def __init__(self, dimension: int = 64) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self._dimension
            for token in tokenize(text):
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "big") % self._dimension
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vector[index] += sign
            norm = math.sqrt(sum(v * v for v in vector))
            if norm > 0:
                vector = [v / norm for v in vector]
            vectors.append(vector)
        return vectors


class SemanticEmbedderUnavailable(RuntimeError):
    """fastembed or its model is unavailable; fall back to BM25."""


class FastEmbedEmbedder:
    """Local semantic embeddings via fastembed (ONNX, CPU).

    Default model sentence-transformers/all-MiniLM-L6-v2: 384
    dimensions, ~87 MB on disk, a few hundred MB RAM at inference with
    ``threads=2`` -- feasible alongside the running stack, unlike a
    torch sentence-transformers install.  Vectors are L2-normalized so
    cosine similarity is a dot product.  Construction raises
    :class:`SemanticEmbedderUnavailable` when fastembed is not
    installed or the model cannot be downloaded/loaded (offline), so
    callers can fall back to BM25 explicitly rather than silently.
    """

    def __init__(
        self,
        model_name: str = DEFAULT_SEMANTIC_MODEL,
        *,
        dimension: int = DEFAULT_SEMANTIC_DIMENSION,
        threads: int = 2,
        cache_dir: str | None = None,
    ) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        self.model_name = model_name
        self._dimension = dimension
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise SemanticEmbedderUnavailable(
                "fastembed is not installed (pip install fastembed); "
                "semantic embeddings unavailable, use BM25"
            ) from exc
        try:
            self._model = TextEmbedding(
                model_name=model_name,
                threads=threads,
                cache_dir=cache_dir or os.environ.get("FASTEMBED_CACHE_PATH"),
            )
        except Exception as exc:  # download/load failure (e.g. offline)
            raise SemanticEmbedderUnavailable(
                f"could not load semantic model {model_name!r}: {exc}"
            ) from exc

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def label(self) -> str:
        return f"fastembed:{self.model_name} ({self._dimension}-d semantic, ONNX CPU)"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for raw in self._model.embed(list(texts)):
            vector = [float(value) for value in raw]
            if len(vector) != self._dimension:
                raise ValueError(
                    f"model {self.model_name!r} produced dimension "
                    f"{len(vector)}, expected {self._dimension}"
                )
            norm = math.sqrt(sum(v * v for v in vector))
            if norm > 0:
                vector = [v / norm for v in vector]
            vectors.append(vector)
        return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise ValueError(f"dimension mismatch: {len(a)} vs {len(b)}")
    if not a:
        raise ValueError("cannot compare empty vectors")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def lexical_overlap_score(query_text: str, document_text: str) -> float:
    """Fraction of distinct query tokens present in the document, in [0, 1]."""

    query_tokens = set(tokenize(query_text))
    if not query_tokens:
        return 0.0
    document_tokens = set(tokenize(document_text))
    return len(query_tokens & document_tokens) / len(query_tokens)


def validate_embeddings(
    vectors: Sequence[Sequence[float]], *, dimension: int, expected_count: int
) -> None:
    """Check an embedder honoured the contract; raise ValueError otherwise."""

    if len(vectors) != expected_count:
        raise ValueError(f"expected {expected_count} vectors, got {len(vectors)}")
    for vector in vectors:
        if len(vector) != dimension:
            raise ValueError(f"expected dimension {dimension}, got {len(vector)}")
        if any(not math.isfinite(v) for v in vector):
            raise ValueError("embedding contains non-finite values")
