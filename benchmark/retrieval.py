"""Small in-process retriever over the docs corpus, used by the FixedLargeFull baseline."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from neuroroute.executor.adapters.embeddings import Embedder
from neuroroute.executor.rag import Chunk, chunk_markdown, load_corpus

__all__ = ["Chunk", "Retriever", "chunk_markdown", "load_corpus"]

_EMBED_BATCH = 64


class Retriever:
    """Cosine top-k over embedded chunks; chunk vectors are cached on disk."""

    def __init__(
        self, chunks: list[Chunk], embedder: Embedder, cache_path: Path | None = None
    ) -> None:
        if not chunks:
            raise ValueError("retriever needs at least one chunk")
        self.chunks = chunks
        self.embedder = embedder
        self.cache_path = cache_path
        self._matrix: np.ndarray | None = None
        self.setup_tokens = 0

    def _key(self, chunk: Chunk) -> str:
        raw = f"{self.embedder.model_ref}\n{chunk.source}\n{chunk.text}"
        return hashlib.sha256(raw.encode()).hexdigest()

    async def ensure_index(self) -> None:
        if self._matrix is not None:
            return
        cached: dict[str, list[float]] = {}
        if self.cache_path and self.cache_path.exists():
            cached = json.loads(self.cache_path.read_text())
        keys = [self._key(c) for c in self.chunks]
        missing = [i for i, k in enumerate(keys) if k not in cached]
        for start in range(0, len(missing), _EMBED_BATCH):
            batch = missing[start : start + _EMBED_BATCH]
            result = await self.embedder.embed([self.chunks[i].text for i in batch])
            self.setup_tokens += result.tokens
            for i, vector in zip(batch, result.vectors, strict=True):
                cached[keys[i]] = vector
        if missing and self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(cached))
        matrix = np.array([cached[k] for k in keys], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        self._matrix = matrix / np.where(norms == 0, 1, norms)

    async def search(self, query: str, k: int = 4) -> tuple[list[tuple[Chunk, float]], int]:
        """Top-k chunks with cosine scores, and the tokens spent embedding the query."""
        await self.ensure_index()
        assert self._matrix is not None
        result = await self.embedder.embed([query])
        vector = np.array(result.vectors[0], dtype=np.float32)
        vector /= np.linalg.norm(vector) or 1.0
        scores = self._matrix @ vector
        top = np.argsort(-scores)[:k]
        return [(self.chunks[i], float(scores[i])) for i in top], result.tokens
