"""Record a demo run once, then preload it into the response cache before a demo.

    uv run python scripts/demo_seed.py record     # routes the demo queries through the API
    uv run python scripts/demo_seed.py load       # writes the recorded answers into Redis
    docker compose exec api python scripts/demo_seed.py load

`record` calls the running API with the cache off and saves the full results to
scripts/demo_run.json (committed). `load` stores each confident recorded answer as an
exact cache entry, without any model or embedding call, so typing a demo query (in the
recorded mode) is answered from the cache even when the model APIs are rate-limited.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from neuroroute.cache.semantic import (  # noqa: E402
    MemoryCacheBackend,
    RedisCacheBackend,
    SemanticCache,
    is_cacheable,
)
from neuroroute.types import RouteResult  # noqa: E402

RUN_FILE = ROOT / "scripts" / "demo_run.json"
DEMO_MODE = "balanced"
DEMO_QUERIES = [
    # Ambiguous on purpose ("three times more"): it either starts above tier 1 or
    # tier 1's samples disagree and the route escalates.
    "Luke ate 2 hot dogs. Thomas ate three times more hot dogs than Luke. "
    "John ate half the amount Thomas ate. How many more hot dogs did John eat than Luke?",
    "What is the capital of Australia?",
    "What is 15% of 240?",
    "A train travels 300 km in 2.5 hours and then 180 km in 1.5 hours. "
    "What is its average speed for the whole trip?",
    "Write a Python function is_palindrome(s) that ignores case and spaces.",
    "According to the FastAPI docs, how do I run a background task after returning a response?",
    "Prove that there are infinitely many prime numbers.",
    "Hi! What can you help me with?",
]
DEMO_TTL_S = 30 * 24 * 3600


def record(
    api_url: str, queries: list[str], mode: str = DEMO_MODE, transport: Any = None
) -> dict[str, Any]:
    import httpx

    runs = []
    from neuroroute.api.auth import client_headers

    with httpx.Client(
        base_url=api_url.rstrip("/"), timeout=180, transport=transport, headers=client_headers()
    ) as client:
        for query in queries:
            response = client.post("/route", json={"query": query, "mode": mode,
                                                   "use_cache": False})  # fmt: skip
            response.raise_for_status()
            result = response.json()
            runs.append({"query": query, "mode": mode, "result": result})
            print(f"  {result['total_cost_usd']:.6f} USD  tier path {result['path']}  {query[:60]}")
    return {"recorded_at": datetime.now(UTC).isoformat(timespec="seconds"), "runs": runs}


async def load(run: dict[str, Any], cache: SemanticCache) -> tuple[int, list[str]]:
    """Store the confident recorded answers. Returns (stored, skipped queries)."""
    stored, skipped = 0, []
    for item in run["runs"]:
        result = RouteResult.model_validate(item["result"])
        if not is_cacheable(result, result.profile):
            skipped.append(item["query"])
            continue
        if not await cache.store(item["query"], item["mode"], result, None):
            raise SystemExit("could not write to the cache; is Redis running? (REDIS_URL)")
        stored += 1
    return stored, skipped


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record or preload the demo run.")
    parser.add_argument("command", nargs="?", choices=["record", "load"], default="load")
    parser.add_argument("--file", type=Path, default=RUN_FILE)
    parser.add_argument(
        "--api-url", default=os.environ.get("NEUROROUTE_API_URL") or "http://localhost:8000"
    )
    parser.add_argument(
        "--redis-url", default=os.environ.get("REDIS_URL") or "redis://localhost:6379/0"
    )
    parser.add_argument("--ttl-s", type=int, default=DEMO_TTL_S)
    parser.add_argument("--memory", action="store_true", help=argparse.SUPPRESS)  # tests
    args = parser.parse_args(argv)

    if args.command == "record":
        run = record(args.api_url, DEMO_QUERIES)
        args.file.write_text(json.dumps(run, indent=2) + "\n")
        print(f"saved {len(run['runs'])} routes to {args.file}")
        return

    if not args.file.exists():
        raise SystemExit(f"{args.file} not found; run `record` first")
    run = json.loads(args.file.read_text())
    backend = MemoryCacheBackend() if args.memory else RedisCacheBackend(args.redis_url)
    cache = SemanticCache(backend, None, ttl_s=args.ttl_s)

    async def _load() -> tuple[int, list[str]]:
        try:
            return await load(run, cache)
        finally:
            await cache.aclose()

    stored, skipped = asyncio.run(_load())
    print(f"loaded {stored} demo answers into the cache (recorded {run.get('recorded_at')})")
    for query in skipped:
        print(f"  not cached (not confident): {query[:70]}")


if __name__ == "__main__":
    main()
