"""FastAPI application entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Protocol

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from neuroroute import __version__
from neuroroute.config import Settings, get_settings
from neuroroute.escalation.ladder import EscalationLadder, RouterConfigError
from neuroroute.executor.adapters.registry import AdapterRegistry
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler
from neuroroute.executor.rag import QdrantRetriever, RetrievalHandler
from neuroroute.planner.policy import cached_policy
from neuroroute.telemetry.store import MemoryTelemetryStore, TelemetryStore, create_store
from neuroroute.types import NodeKind, RouteResult, RoutingMode

logger = logging.getLogger(__name__)


class Router(Protocol):
    async def route(
        self, query: str, mode: RoutingMode = "balanced", attachments: list[str] | None = None
    ) -> RouteResult: ...


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=32_000)
    mode: RoutingMode = "balanced"

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class Resources:
    """Network clients owned by a router, closed together on shutdown."""

    def __init__(self, registry: AdapterRegistry, *clients: Any) -> None:
        self.registry = registry
        self.clients = [c for c in clients if c is not None]

    async def aclose(self) -> None:
        await self.registry.aclose()
        for client in self.clients:
            await client.close()


def build_router(settings: Settings, store: TelemetryStore) -> tuple[EscalationLadder, Resources]:
    """Wire the ladder with real adapters. Returns the ladder and the resources to close."""
    policy = cached_policy(settings.policies_path)
    registry = AdapterRegistry(settings)
    embedder = registry.embedder()
    handlers: dict[NodeKind, Any] = {
        NodeKind.LLM: LLMNodeHandler(registry),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, embedder),
    }
    qdrant = None
    if settings.rag_enabled and embedder is not None:
        from qdrant_client import AsyncQdrantClient

        qdrant = AsyncQdrantClient(url=settings.qdrant_url, timeout=3)
        retriever = QdrantRetriever(qdrant, embedder, settings.qdrant_collection)
        handlers[NodeKind.RAG] = RetrievalHandler(retriever, top_k=settings.rag_top_k)
    ladder = EscalationLadder(settings, policy, handlers, recorder=store)
    return ladder, Resources(registry, qdrant)


def create_app(*, router: Router | None = None, store: TelemetryStore | None = None) -> FastAPI:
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
            if app.state.store is not None:
                await app.state.store.close()

    app = FastAPI(title="NeuroRoute", version=__version__, lifespan=lifespan)
    app.state.router = router
    app.state.store = store
    app.state.registry = None

    def get_router(request: Request) -> Router:
        state = request.app.state
        if state.router is None:
            if state.store is None:
                state.store = MemoryTelemetryStore()
            state.router, state.registry = build_router(get_settings(), state.store)
        return state.router

    @app.get("/health")
    async def health(request: Request) -> dict[str, object]:
        settings = get_settings()
        store_ = request.app.state.store
        return {
            "status": "ok",
            "version": __version__,
            "models": settings.tier_models(),
            "providers": settings.enabled_providers(),
            "telemetry": store_.backend if store_ is not None else "not_started",
        }

    @app.post("/route", response_model=RouteResult)
    async def route(body: RouteRequest, request: Request) -> RouteResult:
        try:
            result = await get_router(request).route(body.query, body.mode)
        except RouterConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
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

    return app


app = create_app()
