"""Load the documentation corpus into Qdrant when the collection is missing or empty.

    uv run python scripts/ensure_corpus.py
    docker compose run --rm rag-init          # what `docker compose up` runs once

Downloads the pinned FastAPI tutorial pages if they are not on disk, then ingests them
(about $0.002 of embeddings). A collection that already has points is left alone. Every
failure (no network, no key, Qdrant down) is printed and the script still exits 0, so
it never stops the API from starting; retrieval is then simply unavailable.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from neuroroute.executor.adapters.embeddings import Embedder  # noqa: E402
from neuroroute.executor.rag import ingest, load_corpus  # noqa: E402

CORPUS_DIR = ROOT / "benchmark" / "corpus" / "fastapi"


async def ensure(
    client: Any,
    embedder: Embedder,
    collection: str,
    corpus_dir: Path = CORPUS_DIR,
    download: Callable[[Path], int] | None = None,
) -> str:
    """Ingest the corpus if `collection` has no points. Returns what was done."""
    if await client.collection_exists(collection):
        points = (await client.count(collection, exact=True)).count
        if points:
            return f"'{collection}' already has {points} chunks; nothing to do"
    chunks = load_corpus(corpus_dir)
    if not chunks and download is not None:
        fetched = download(corpus_dir)
        print(f"downloaded {fetched} documentation pages to {corpus_dir}")
        chunks = load_corpus(corpus_dir)
    if not chunks:
        return f"no documentation corpus in {corpus_dir}; retrieval stays empty"
    count, tokens = await ingest(chunks, embedder, client, collection)
    return f"ingested {count} chunks into '{collection}' ({tokens} embedding tokens)"


async def wait_for_qdrant(client: Any, attempts: int = 30, delay_s: float = 1.0) -> None:
    """Qdrant accepts connections a few seconds after its container starts."""
    for attempt in range(attempts):
        try:
            await client.get_collections()
            return
        except Exception:
            if attempt == attempts - 1:
                raise
            await asyncio.sleep(delay_s)


def download_corpus(corpus_dir: Path) -> int:
    import httpx

    from benchmark.datasets.build import download_corpus as fetch

    with httpx.Client(timeout=30, follow_redirects=True) as http:
        return fetch(http, corpus_dir)


async def _main() -> None:
    from qdrant_client import AsyncQdrantClient

    from neuroroute.config import get_settings
    from neuroroute.executor.adapters.registry import AdapterRegistry

    settings = get_settings()
    if not settings.rag_enabled:
        print("RAG_ENABLED is false; skipping the corpus")
        return
    registry = AdapterRegistry(settings)
    embedder = registry.embedder()
    if embedder is None:
        print("EMBEDDING_MODEL is not set; skipping the corpus")
        await registry.aclose()
        return
    client = AsyncQdrantClient(url=settings.qdrant_url, timeout=30)
    try:
        await wait_for_qdrant(client)
        print(await ensure(client, embedder, settings.qdrant_collection,
                           download=download_corpus))  # fmt: skip
    finally:
        await client.close()
        await registry.aclose()


def main() -> None:
    try:
        asyncio.run(_main())
    except Exception as exc:  # never block the API from starting
        print(f"corpus not loaded ({type(exc).__name__}: {exc}); retrieval stays empty")


if __name__ == "__main__":
    main()
