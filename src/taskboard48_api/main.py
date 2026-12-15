"""FastAPI entry point for taskboard48-api."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import structlog
from fastapi import Depends, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from . import __version__
from .logging_config import configure_logging
from .metrics import MetricsMiddleware
from .tasks import (
    PostgresTaskStore,
    StoreUnavailable,
    TaskRepository,
    get_task_store,
)
from .tasks import router as tasks_router
from .tracing import configure_tracing, tracing_enabled

configure_logging(level=os.environ.get("LOG_LEVEL", "INFO"))
if tracing_enabled():
    configure_tracing()

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    store = get_task_store()
    if isinstance(store, PostgresTaskStore):
        try:
            await run_in_threadpool(store.ensure_schema)
        except StoreUnavailable:
            logger.warning("ensure_schema_failed_at_startup")
    try:
        yield
    finally:
        if isinstance(store, PostgresTaskStore):
            await run_in_threadpool(store.close)


app = FastAPI(title="taskboard48-api", version=__version__, lifespan=lifespan)
app.add_middleware(MetricsMiddleware)
app.include_router(tasks_router)
if tracing_enabled():
    FastAPIInstrumentor.instrument_app(app)


class HealthResponse(BaseModel):
    status: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe — returns 200 as long as the process is responding."""
    return HealthResponse(status="ok")


@app.get("/ready", response_model=HealthResponse)
def ready(store: Annotated[TaskRepository, Depends(get_task_store)]) -> HealthResponse:
    """Readiness probe — 200 when the database answers, else 503."""
    try:
        store.ping()
    except StoreUnavailable as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return HealthResponse(status="ready")


@app.get("/ping")
def ping() -> dict[str, str]:
    """Simple ping endpoint."""
    return {"pong": "taskboard48-api"}


@app.get("/metrics")
def metrics() -> Response:
    """Prometheus scrape endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
