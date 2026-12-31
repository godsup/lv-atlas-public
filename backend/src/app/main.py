"""FastAPI application factory.

Run with: uvicorn app.main:create_app --factory
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api.admin import router as admin_router
from app.api.admin_satire import router as admin_satire_router
from app.api.health import router as health_router
from app.api.military import router as military_router
from app.api.satire import router as satire_router
from app.api.share import router as share_router
from app.api.stories import router as stories_router
from app.api.weather import router as weather_router
from app.config import Settings, get_settings
from app.db import create_db_engine
from app.log import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    show_docs = settings.app_env != "production"
    app = FastAPI(
        title="lv-atlas API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if show_docs else None,
        openapi_url="/api/openapi.json" if show_docs else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.include_router(health_router, prefix="/api")
    app.include_router(stories_router, prefix="/api")
    app.include_router(admin_router, prefix="/api")
    app.include_router(satire_router, prefix="/api")
    app.include_router(weather_router, prefix="/api")
    app.include_router(military_router, prefix="/api")
    app.include_router(share_router, prefix="/api")
    app.include_router(admin_satire_router, prefix="/api")
    return app
