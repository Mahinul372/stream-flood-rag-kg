"""Embedding contract plus a deterministic test embedder.

``DeterministicTestEmbedder`` is a hashing embedder for contract/unit
tests ONLY: it captures token overlap, not semantics, and must never be
used for research retrieval claims.  A real embedder (CPU-lightweight
local model or an explicitly approved service -- none is assumed) plugs
in through the same :class:`Embedder` protocol.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol, Sequence, runtime_checkable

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
