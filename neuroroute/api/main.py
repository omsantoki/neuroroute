"""FastAPI application entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Protocol

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field, field_validator

from neuroroute import __version__
from neuroroute.analyzer.learned import LearnedRouter, TierSuggester
from neuroroute.api.auth import key_middleware
from neuroroute.api.limits import (
    FallbackLimitStore,
    LimitStore,
    MemoryLimitStore,
    RedisLimitStore,
    UsageLimits,
)
from neuroroute.api.openai_compat import build_openai_router
from neuroroute.cache.semantic import CacheBackend, RedisCacheBackend, SemanticCache
from neuroroute.confidence.verifier import LLMVerifierHandler
from neuroroute.config import Settings, get_settings
from neuroroute.escalation.ladder import EscalationLadder, RouterConfigError
from neuroroute.executor.adapters.registry import AdapterRegistry
from neuroroute.executor.audio import AudioHandler, WhisperTranscriber
from neuroroute.executor.nodes import (
    LLMNodeHandler,
    SelfConsistencyHandler,
    VerifierNodeHandler,
)
from neuroroute.executor.rag import QdrantRetriever, RetrievalHandler
from neuroroute.executor.tools import ToolHandler
from neuroroute.executor.tools.web_search import TavilySearch, WikipediaSearch
from neuroroute.executor.vision import VisionHandler
from neuroroute.planner.policy import Policy, cached_policy
from neuroroute.telemetry.store import MemoryTelemetryStore, TelemetryStore, create_store
from neuroroute.types import Attachment, NodeKind, RouteResult, RoutingMode

logger = logging.getLogger(__name__)


class Router(Protocol):
    async def route(
        self,
        query: str,
        mode: RoutingMode = "balanced",
        attachments: list[Attachment] | None = None,
        *,
        use_cache: bool = True,
    ) -> RouteResult: ...


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=32_000)
    mode: RoutingMode = "balanced"
    use_cache: bool = True

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class FeedbackRequest(BaseModel):
    query_id: str = Field(min_length=1, max_length=64)
    correct: bool
    comment: str | None = Field(default=None, max_length=1000)


class Resources:
    """Network clients owned by a router, closed together on shutdown."""

    def __init__(self, registry: AdapterRegistry, *clients: Any) -> None:
        self.registry = registry
        self.clients = [c for c in clients if c is not None]

    async def aclose(self) -> None:
        await self.registry.aclose()
        for client in self.clients:
            close = getattr(client, "close", None) or client.aclose
            await close()


def build_suggester(
    settings: Settings, registry: AdapterRegistry, embedder: Any
) -> TierSuggester | None:
    """Learned tier router, if a trained model exists and matches the embedding model."""
    router = LearnedRouter.load(settings.router_model_path)
    if router is None or embedder is None:
        return None
    if router.embedding_model != embedder.model_ref:
        logger.warning(
            "router model was trained with %s, not %s; using policy rules",
            router.embedding_model, embedder.model_ref,
        )  # fmt: skip
        return None
    tiebreak = registry.for_setting("model_tier1") if settings.model_tier1.strip() else None
    return TierSuggester(router, embedder, tiebreak)


def build_router(
    settings: Settings,
    store: TelemetryStore,
    *,
    cache_backend: CacheBackend | None = None,
    policy: Policy | None = None,
) -> tuple[EscalationLadder, Resources]:
    """Wire the ladder with real adapters. Returns the ladder and the resources to close.

    The response cache is used only when `cache_backend` is given (the API does; the
    benchmark does not, so its numbers measure routing alone). `policy` replaces the
    configured policy file (the benchmark's ablation variants).
    """
    policy = policy or cached_policy(settings.policies_path)
    registry = AdapterRegistry(settings)
    embedder = registry.embedder()
    web_search: TavilySearch | WikipediaSearch | None = None
    if settings.tavily_api_key is not None:
        web_search = TavilySearch(settings.tavily_api_key.get_secret_value())
    elif settings.web_search_fallback:
        web_search = WikipediaSearch()
    handlers: dict[NodeKind, Any] = {
        NodeKind.LLM: LLMNodeHandler(registry),
        NodeKind.VERIFIER: VerifierNodeHandler(
            SelfConsistencyHandler(policy.confidence, embedder),
            LLMVerifierHandler(registry, policy.confidence),
        ),
        NodeKind.TOOL: ToolHandler(web_search),
        NodeKind.VISION: VisionHandler(registry),
        NodeKind.AUDIO: AudioHandler(WhisperTranscriber(settings.whisper_model)),
    }
    qdrant = None
    if settings.rag_enabled and embedder is not None:
        from qdrant_client import AsyncQdrantClient

        qdrant = AsyncQdrantClient(url=settings.qdrant_url, timeout=3)
        retriever = QdrantRetriever(qdrant, embedder, settings.qdrant_collection)
        handlers[NodeKind.RAG] = RetrievalHandler(retriever, top_k=settings.rag_top_k)
    cache = None
    if cache_backend is not None:
        cache = SemanticCache(
            cache_backend, embedder, threshold=settings.cache_similarity_threshold,
            ttl_s=settings.cache_ttl_s, max_entries=settings.cache_max_entries,
        )  # fmt: skip
    ladder = EscalationLadder(
        settings, policy, handlers, recorder=store,
        suggester=build_suggester(settings, registry, embedder), cache=cache,
    )  # fmt: skip
    return ladder, Resources(registry, qdrant, web_search, cache)


async def is_cached(
    router: Router, query: str, mode: str, attachments: list[Attachment] | None, use_cache: bool
) -> bool:
    """True if the router's cache would answer this request (served free over the cap)."""
    cache = getattr(router, "cache", None)
    if cache is None or not use_cache or attachments:
        return False
    return (await cache.lookup(query, mode)).hit is not None


def build_limits(settings: Settings) -> UsageLimits:
    """Usage limits from settings; counters in Redis only when a limit is on."""
    on = settings.rate_limit_per_minute > 0 or settings.daily_budget_usd > 0
    store: LimitStore = (
        FallbackLimitStore(RedisLimitStore(settings.redis_url)) if on else MemoryLimitStore()
    )
    return UsageLimits(
        store, per_minute=settings.rate_limit_per_minute,
        daily_budget_usd=settings.daily_budget_usd, trusted_hops=settings.trusted_proxy_hops,
    )  # fmt: skip


def create_app(
    *,
    router: Router | None = None,
    store: TelemetryStore | None = None,
    limits: UsageLimits | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if app.state.store is None:
            try:
                app.state.store = await create_store(get_settings())
            except Exception as exc:  # settings invalid: still serve /health
                logger.warning("telemetry not started (%s)", type(exc).__name__)
                app.state.store = MemoryTelemetryStore()
        try:
            yield
        finally:
            if app.state.registry is not None:
                await app.state.registry.aclose()
            if app.state.limits is not None:
                await app.state.limits.aclose()
            if app.state.store is not None:
                await app.state.store.close()

    app = FastAPI(title="NeuroRoute", version=__version__, lifespan=lifespan)

    def expected_key() -> str | None:
        try:
            key = get_settings().gateway_api_key
        except Exception:  # settings invalid: endpoints report that themselves
            return None
        return key.get_secret_value() if key is not None else None

    app.middleware("http")(key_middleware(expected_key))
    app.state.router = router
    app.state.store = store
    app.state.registry = None
    app.state.limits = limits

    def get_limits(request: Request) -> UsageLimits:
        state = request.app.state
        if state.limits is None:
            try:
                settings = get_settings()
            except Exception:  # settings invalid: routing reports that itself
                return UsageLimits(MemoryLimitStore())
            state.limits = build_limits(settings)
        return state.limits

    def get_router(request: Request) -> Router:
        state = request.app.state
        if state.router is None:
            if state.store is None:
                state.store = MemoryTelemetryStore()
            settings = get_settings()
            backend = RedisCacheBackend(settings.redis_url) if settings.cache_enabled else None
            state.router, state.registry = build_router(
                settings, state.store, cache_backend=backend
            )
        return state.router

    @app.get("/health")
    async def health(request: Request) -> dict[str, object]:
        settings = get_settings()
        store_ = request.app.state.store
        body: dict[str, object] = {
            "status": "ok",
            "version": __version__,
            "models": settings.tier_models(),
            "providers": settings.enabled_providers(),
            "telemetry": store_.backend if store_ is not None else "not_started",
        }
        try:  # the bar each mode's answers must clear; shown by the web frontend
            modes = cached_policy(settings.policies_path).modes
            body["thresholds"] = {name: m.threshold for name, m in modes.items()}
        except Exception:  # an unloadable policy must not fail the health check
            logger.warning("routing policy could not be loaded for /health", exc_info=True)
        return body

    @app.get("/telemetry/recent")
    async def telemetry_recent(
        request: Request, limit: Annotated[int, Query(ge=1, le=500)] = 50
    ) -> dict[str, Any]:
        store_ = request.app.state.store
        if store_ is None:
            return {"backend": "not_started", "queries": []}
        return {"backend": store_.backend, "queries": await store_.recent(limit)}

    async def run_route(
        request: Request,
        query: str,
        mode: RoutingMode,
        attachments: list[Attachment] | None = None,
        use_cache: bool = True,
    ) -> RouteResult:
        limits = get_limits(request)
        rate = await limits.check_rate(request)
        if not rate.allowed:
            raise HTTPException(
                status_code=429, detail=rate.message,
                headers={"Retry-After": str(rate.retry_after_s)},
            )  # fmt: skip
        try:
            router = get_router(request)
            if await limits.over_budget() and not await is_cached(
                router, query, mode, attachments, use_cache
            ):
                raise HTTPException(status_code=429, detail=limits.budget_message())
            result = await router.route(query, mode, attachments, use_cache=use_cache)
        except RouterConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        await limits.record(result.total_cost_usd)
        if result.stop_reason == "error":
            errors = [f"{n.node_id}: {n.error}" for n in result.nodes if n.error]
            raise HTTPException(
                status_code=502,
                detail={
                    "message": "no model attempt produced a usable answer",
                    "query_id": result.query_id,
                    "errors": errors,
                },
            )
        return result

    @app.post("/route", response_model=RouteResult)
    async def route(body: RouteRequest, request: Request) -> RouteResult:
        return await run_route(request, body.query, body.mode, use_cache=body.use_cache)

    @app.post("/route/upload", response_model=RouteResult)
    async def route_upload(
        request: Request,
        query: Annotated[str, Form(min_length=1, max_length=32_000)],
        files: Annotated[list[UploadFile], File()],
        mode: Annotated[RoutingMode, Form()] = "balanced",
    ) -> RouteResult:
        if not query.strip():
            raise HTTPException(status_code=422, detail="query must not be blank")
        limit = int(get_settings().max_upload_mb * 1024 * 1024)
        attachments = []
        for upload in files:
            data = await upload.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(
                    status_code=413, detail=f"{upload.filename} exceeds the upload limit"
                )
            attachments.append(
                Attachment(
                    filename=upload.filename or "upload",
                    content_type=upload.content_type or "",
                    data=data,
                )
            )
        return await run_route(request, query, mode, attachments)

    @app.post("/feedback")
    async def feedback(body: FeedbackRequest, request: Request) -> dict[str, Any]:
        store_ = request.app.state.store
        if store_ is None:
            raise HTTPException(status_code=503, detail="telemetry store is not started")
        query = await store_.record_feedback(body.query_id, body.correct, body.comment)
        if query is None:
            raise HTTPException(status_code=404, detail=f"unknown query_id {body.query_id}")
        evicted = False
        if not body.correct:  # never serve a reported wrong answer again
            try:
                cache = getattr(get_router(request), "cache", None)
            except Exception:  # settings incomplete: nothing cached either
                cache = None
            if cache is not None:
                evicted = await cache.invalidate(query["query"], query["mode"])
        return {"status": "recorded", "query_id": body.query_id, "cache_evicted": evicted}

    @app.get("/feedback")
    async def feedback_list(
        request: Request, limit: Annotated[int, Query(ge=1, le=1000)] = 100
    ) -> dict[str, Any]:
        store_ = request.app.state.store
        return {"labels": await store_.feedback(limit) if store_ is not None else []}

    app.include_router(build_openai_router(run_route))
    return app


app = create_app()
