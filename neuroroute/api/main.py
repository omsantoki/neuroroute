"""FastAPI application entry point."""

from __future__ import annotations

from fastapi import FastAPI

from neuroroute import __version__
from neuroroute.config import get_settings


def create_app() -> FastAPI:
    app = FastAPI(title="NeuroRoute", version=__version__)

    @app.get("/health")
    async def health() -> dict[str, object]:
        settings = get_settings()
        return {
            "status": "ok",
            "version": __version__,
            "models": settings.tier_models(),
            "providers": settings.enabled_providers(),
        }

    return app


app = create_app()
