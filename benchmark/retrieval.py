"""Small in-process retriever over the docs corpus, used by the FixedLargeFull baseline."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from neuroroute.executor.adapters.embeddings import Embedder

_HEADING = re.compile(r"(?m)^(?=#{1,3} )")
_EMBED_BATCH = 64


@dataclass(frozen=True)
class Chunk:
    source: str
    text: str


def chunk_markdown(text: str, source: str, max_chars: int = 800) -> list[Chunk]:
    """Split on headings, then pack paragraphs into chunks of at most `max_chars`."""
    chunks: list[Chunk] = []
    for section in _HEADING.split(text):
        paragraphs = [p.strip() for p in section.split("\n\n") if p.strip()]
        current = ""
        for para in paragraphs:
            if current and len(current) + len(para) + 2 > max_chars:
                chunks.append(Chunk(source, current))
                current = ""
            current = f"{current}\n\n{para}" if current else para
            while len(current) > max_chars:
                chunks.append(Chunk(source, current[:max_chars]))
                current = current[max_chars:]
        if current:
            chunks.append(Chunk(source, current))
    return chunks


def load_corpus(corpus_dir: Path, max_chars: int = 800) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(corpus_dir.glob("*.md")):
        chunks.extend(chunk_markdown(path.read_text(), path.name, max_chars))
    return chunks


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
