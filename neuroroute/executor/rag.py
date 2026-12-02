"""Retrieval-augmented generation: chunking, Qdrant ingestion and top-k retrieval.

uv run python -m neuroroute.executor.rag ingest benchmark/corpus/fastapi
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from neuroroute.executor.adapters.embeddings import Embedder
from neuroroute.executor.runner import RunContext
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import ExecutionNode, NodeResult

_HEADING = re.compile(r"(?m)^(?=#{1,3} )")
_EMBED_BATCH = 64
_ID_NAMESPACE = uuid.UUID("6f1c2a4e-9d1b-4c37-8a55-0b7e4d2c9f10")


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
    """Chunk every Markdown file in a directory, in file-name order."""
    chunks: list[Chunk] = []
    for path in sorted(Path(corpus_dir).glob("*.md")):
        chunks.extend(chunk_markdown(path.read_text(), path.name, max_chars))
    return chunks


def point_id(chunk: Chunk) -> str:
    """Deterministic point id, so re-ingesting the same chunk never duplicates it."""
    digest = hashlib.sha256(f"{chunk.source}\n{chunk.text}".encode()).hexdigest()
    return str(uuid.uuid5(_ID_NAMESPACE, digest))


async def ingest(
    chunks: list[Chunk], embedder: Embedder, client: Any, collection: str
) -> tuple[int, int]:
    """Recreate `collection` with the given chunks. Returns (points, embedding tokens)."""
    from qdrant_client import models

    if not chunks:
        raise ValueError("nothing to ingest")
    vectors: list[list[float]] = []
    tokens = 0
    for start in range(0, len(chunks), _EMBED_BATCH):
        batch = chunks[start : start + _EMBED_BATCH]
        result = await embedder.embed([c.text for c in batch])
        vectors.extend(result.vectors)
        tokens += result.tokens
    if await client.collection_exists(collection):
        await client.delete_collection(collection)
    await client.create_collection(
        collection,
        vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
    )
    points = [
        models.PointStruct(
            id=point_id(chunk), vector=vector, payload={"source": chunk.source, "text": chunk.text}
        )
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    for start in range(0, len(points), 256):
        await client.upsert(collection, points=points[start : start + 256], wait=True)
    return len(points), tokens


class Hit(BaseModel):
    source: str
    text: str
    score: float


class RetrievalResult(BaseModel):
    hits: list[Hit] = Field(default_factory=list)
    tokens: int = 0
    embedding_model: str = ""

    @property
    def top_score(self) -> float:
        return max((h.score for h in self.hits), default=0.0)

    def as_context(self) -> str:
        return "\n\n".join(
            f"[{i}] (source: {h.source})\n{h.text}" for i, h in enumerate(self.hits, 1)
        )


class QdrantRetriever:
    """Embeds the query and returns the nearest chunks from a Qdrant collection."""

    def __init__(self, client: Any, embedder: Embedder, collection: str) -> None:
        self.client = client
        self.embedder = embedder
        self.collection = collection

    async def search(self, query: str, k: int = 4) -> RetrievalResult:
        embedded = await self.embedder.embed([query])
        response = await self.client.query_points(
            self.collection, query=embedded.vectors[0], limit=k, with_payload=True
        )
        hits = [
            Hit(
                source=str((p.payload or {}).get("source", "")),
                text=str((p.payload or {}).get("text", "")),
                score=float(p.score),
            )
            for p in response.points
        ]
        return RetrievalResult(
            hits=hits, tokens=embedded.tokens, embedding_model=self.embedder.model_ref
        )


class RetrievalHandler:
    """Node handler for `rag` nodes: returns numbered excerpts and the top score."""

    def __init__(self, retriever: Any, *, top_k: int = 4, prices: PriceTable | None = None) -> None:
        self.retriever = retriever
        self.top_k = top_k
        self.prices = prices or default_price_table()

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        k = int(node.params.get("top_k", self.top_k))
        result = await self.retriever.search(ctx.query, k)
        cost = 0.0
        if result.embedding_model and result.tokens:
            cost = self.prices.cost(result.embedding_model, result.tokens, 0).usd
        return NodeResult(
            node_id=node.id,
            kind=node.kind,
            model=result.embedding_model or None,
            output=result.as_context(),
            tokens_in=result.tokens,
            cost_usd=cost,
            data={
                "hits": [h.model_dump() for h in result.hits],
                "top_score": result.top_score,
                "context_label": "Documentation excerpts",
            },
        )


async def _ingest_cli(corpus_dir: Path) -> None:
    from qdrant_client import AsyncQdrantClient

    from neuroroute.config import get_settings
    from neuroroute.executor.adapters.registry import AdapterRegistry

    settings = get_settings()
    registry = AdapterRegistry(settings)
    embedder = registry.embedder()
    if embedder is None:
        raise SystemExit("EMBEDDING_MODEL is not set")
    client = AsyncQdrantClient(url=settings.qdrant_url, timeout=30)
    try:
        chunks = load_corpus(corpus_dir)
        count, tokens = await ingest(chunks, embedder, client, settings.qdrant_collection)
        cost = default_price_table().cost(embedder.model_ref, tokens, 0).usd
        print(
            f"ingested {count} chunks from {corpus_dir} into '{settings.qdrant_collection}' "
            f"({tokens} tokens, ${cost:.5f})"
        )
    finally:
        await client.close()
        await registry.aclose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Manage the RAG corpus in Qdrant.")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest_cmd = sub.add_parser("ingest", help="(re)build the collection from Markdown files")
    ingest_cmd.add_argument("corpus_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "ingest":
        asyncio.run(_ingest_cli(args.corpus_dir))


if __name__ == "__main__":
    main()
