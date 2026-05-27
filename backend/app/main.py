"""
AgentOS Backend — FastAPI application entry point.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.telemetry.logger import configure_logging

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown events."""
    import logging
    logger = logging.getLogger("agentos.startup")
    logger.info("AgentOS %s starting (%s)", settings.APP_VERSION, settings.APP_ENV)
    yield
    logger.info("AgentOS shutting down")


app = FastAPI(
    title="AgentOS API",
    description=(
        "Production multi-agent orchestration platform. "
        "Model-agnostic, RBAC-protected, streaming-enabled."
    ),
    version=settings.APP_VERSION,
    docs_url="/docs" if not settings.is_production else None,
    redoc_url="/redoc" if not settings.is_production else None,
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request timing middleware ─────────────────────────────────────────────────
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time"] = f"{(time.perf_counter() - start) * 1000:.2f}ms"
    return response


# ── Global error handlers ─────────────────────────────────────────────────────
@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


# ── Routes ───────────────────────────────────────────────────────────────────
from app.api import users, projects, agents, runs, model_providers, webhooks, decisions, memory, hitl, reviews, tasks, uploads  # noqa: E402

app.include_router(users.router)
app.include_router(projects.router)
app.include_router(agents.router)
app.include_router(runs.router)
app.include_router(model_providers.router)
app.include_router(webhooks.router)
app.include_router(decisions.router)
app.include_router(memory.router)
app.include_router(hitl.router)
app.include_router(reviews.router)
app.include_router(tasks.router)
app.include_router(uploads.router)


# ── Health check ─────────────────────────────────────────────────────────────
@app.get("/health", tags=["system"])
async def health():
    return {"status": "ok", "version": settings.APP_VERSION, "env": settings.APP_ENV}


@app.get("/", tags=["system"])
async def root():
    return {"app": "AgentOS", "version": settings.APP_VERSION, "docs": "/docs"}
