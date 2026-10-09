"""An in-memory, normalized cosine similarity index backed by NumPy."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from app.rag.models import DocumentChunk, SearchResult


class VectorIndex:
    """Hold document vectors and perform inexpensive CPU similarity search."""

    def __init__(self, chunks: Sequence[DocumentChunk], vectors: Sequence[Sequence[float]]):
        if not chunks or len(chunks) != len(vectors):
            raise ValueError("Each indexed chunk must have one embedding")
        matrix = np.asarray(vectors, dtype=np.float32)
        if matrix.ndim != 2 or matrix.shape[0] != len(chunks):
            raise ValueError("Embeddings must be a consistent two-dimensional matrix")
        norms = np.linalg.norm(matrix, axis=1)
        if not np.all(np.isfinite(matrix)) or np.any(norms <= 0):
            raise ValueError("Embeddings must be finite and non-zero")
        self._matrix = matrix / norms[:, None]
        self._chunks = tuple(chunks)

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int = 5,
        minimum_score: float = 0.0,
    ) -> list[SearchResult]:
        if top_k < 1:
            raise ValueError("top_k must be positive")
        query = np.asarray(query_vector, dtype=np.float32)
        if query.ndim != 1 or query.shape[0] != self._matrix.shape[1]:
            raise ValueError("Query embedding dimension does not match the index")
        norm = float(np.linalg.norm(query))
        if not math.isfinite(norm) or norm <= 0:
            raise ValueError("Query embedding must be finite and non-zero")
        scores = self._matrix @ (query / norm)
        order = np.argsort(scores)[::-1][:top_k]
        return [
            SearchResult(self._chunks[int(i)], float(scores[i]))
            for i in order
            if float(scores[i]) >= minimum_score
        ]
