"""FastAPI application factory, security middleware, exception handlers, and SPA hosting."""

from contextlib import asynccontextmanager
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.v1.routes_chaos import router as chaos_router
from backend.app.api.v1.routes_health import router as health_router
from backend.app.api.v1.routes_iam import router as iam_router
from backend.app.api.v1.routes_incidents import router as incidents_router
from backend.app.api.v1.routes_intelligence import router as intelligence_router
from backend.app.api.v1.routes_inventory import router as inventory_router
from backend.app.api.v1.routes_monitoring import router as monitoring_router
from backend.app.api.v1.routes_recovery import router as recovery_router
from backend.app.api.v1.routes_topology import router as topology_router
from backend.app.core.config import BASE_DIR, get_settings
from backend.app.core.logging import logger, request_id_ctx
from backend.app.core.security import rate_limiter
from backend.app.db import models  # noqa: F401
from backend.app.db.base import Base, get_engine
from backend.app.services.monitoring import monitoring_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure schema exists, enforce production secret guardrails, and start scheduler."""
    import os

    settings = get_settings()
    env_mode = (os.getenv("SURAKSHA_ENV") or settings.environment).lower()
    if env_mode == "production":
        configured_jwt = os.getenv("JWT_SECRET_KEY") or settings.jwt_secret_key or ""
        if len(configured_jwt) < 32:
            raise RuntimeError("Production startup refused: JWT_SECRET_KEY must be set (>= 32 characters).")

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    enable_sched = os.getenv("SURAKSHA_ENABLE_SCHEDULER", str(settings.enable_scheduler)).lower() == "true"
    if enable_sched:
        await monitoring_scheduler.start(tick_seconds=settings.scheduler_tick_seconds)
    logger.info("SURAKSHA Enterprise v3.0 started")
    yield
    await monitoring_scheduler.stop()
    logger.info("SURAKSHA Enterprise v3.0 shutting down")


def create_app() -> FastAPI:
    """Construct and configure the SURAKSHA Enterprise v3.0 FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Multi-tenant digital infrastructure resilience, dependency intelligence, "
            "incident command, chaos engineering, and approval-gated recovery orchestration."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
    )

    @application.middleware("http")
    async def security_observability_middleware(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()

        try:
            if request.url.path.startswith("/api/"):
                client_ip = request.client.host if request.client else "unknown"
                allowed, remaining = rate_limiter.allow(client_ip, settings.rate_limit_per_minute)
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded; retry shortly", "request_id": req_id},
                        headers={"X-Request-ID": req_id, "Retry-After": "60"},
                    )

            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            if settings.environment.lower() == "production":
                response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            if request.url.path.startswith("/api/"):
                response.headers["Cache-Control"] = "no-store"
                if "remaining" in locals():
                    response.headers["X-RateLimit-Remaining"] = str(remaining)

            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(f"{request.method} {request.url.path} -> {response.status_code} ({elapsed_ms}ms)")
            return response
        finally:
            request_id_ctx.reset(token)

    @application.exception_handler(HTTPException)
    async def http_exc_handler(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "request_id": request_id_ctx.get()},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exc_handler(_request: Request, exc: RequestValidationError):
        errs = exc.errors()
        readable = []
        for err in errs[:3]:
            loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
            msg = err.get("msg", "Invalid value")
            readable.append(f"{loc}: {msg}" if loc else msg)
        detail = f"Validation error ({'; '.join(readable)})" if readable else "Validation error"
        return JSONResponse(
            status_code=422,
            content={"detail": detail, "errors": errs, "request_id": request_id_ctx.get()},
        )

    @application.exception_handler(Exception)
    async def unhandled_exc_handler(_request: Request, exc: Exception):
        logger.exception(f"Unhandled error: {exc}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id_ctx.get()},
        )

    for r in (
        iam_router,
        health_router,
        inventory_router,
        topology_router,
        monitoring_router,
        incidents_router,
        recovery_router,
        chaos_router,
        intelligence_router,
    ):
        application.include_router(r, prefix="/api/v1")

    dist_dir = BASE_DIR / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @application.get("/", include_in_schema=False)
    @application.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str = ""):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        dist_index = dist_dir / "index.html"
        if dist_index.exists():
            candidate = dist_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_index))
        legacy_index = BASE_DIR / "frontend" / "index.html"
        if legacy_index.exists():
            return HTMLResponse(legacy_index.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>SURAKSHA Enterprise v3.0 API</h1><p>Frontend build not found.</p>")

    return application


app = create_app()
