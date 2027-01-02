from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import settings
from app.core.app_logging import configure_logging
from app.core.error_handlers import register_exception_handlers
from app.core.middleware import RequestLoggingMiddleware
from app.core.request_capture import RequestCaptureMiddleware
from app.core.security import RateLimitMiddleware, SecurityHeadersMiddleware
from app.db.session import engine
from app.modules.health.router import router as health_router


def _service_version() -> str:
    candidates = (settings.app_name, "ocr-gateway-service", "ocr-gateway-service")
    for name in candidates:
        try:
            return version(name)
        except PackageNotFoundError:
            continue
    return "0.0.0"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    configure_logging(
        app_name=settings.app_name,
        log_enabled=settings.log_enabled,
        log_level=settings.log_level,
        log_format=settings.log_format,
    )
    app = FastAPI(title=settings.app_name, version=_service_version(), lifespan=lifespan)
    app.add_middleware(
        RateLimitMiddleware,
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestCaptureMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    register_exception_handlers(app)

    @app.get("/", tags=["meta"], include_in_schema=False)
    def root() -> dict[str, object]:
        return {
            "name": settings.app_name,
            "version": app.version,
            "status": "ok",
            "apiPrefix": settings.api_prefix,
            "docs": "/docs",
            "openapi": "/openapi.json",
            "health": "/health",
            "ready": "/ready",
            "_system": {
                "env": settings.app_env,
            },
        }

    # Health endpoints are unauthenticated and unprefixed.
    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()


def run() -> None:
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.app_env == "development",
    )
