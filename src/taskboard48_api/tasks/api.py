"""HTTP endpoints for tasks (spec 001 behaviour, spec 002 Postgres storage)."""

import os
import threading
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException

from taskboard48_api.tasks.models import Task, TaskCreate
from taskboard48_api.tasks.postgres import PostgresTaskStore
from taskboard48_api.tasks.store import StoreUnavailable, TaskRepository

logger = structlog.get_logger(__name__)

_UNAVAILABLE_DETAIL = "Task storage is unavailable, please try again"

_store: PostgresTaskStore | None = None
_store_lock = threading.Lock()

router = APIRouter(tags=["tasks"])


def get_task_store() -> TaskRepository:
    """The process-wide store, built lazily; never raises and never connects."""
    global _store
    with _store_lock:
        if _store is None:
            _store = PostgresTaskStore(os.environ.get("DATABASE_URL"))
        return _store


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(
    body: TaskCreate, store: Annotated[TaskRepository, Depends(get_task_store)]
) -> Task:
    try:
        task = store.add(body.title, body.due_date)
    except StoreUnavailable as exc:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE_DETAIL) from exc
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskRepository, Depends(get_task_store)]) -> list[Task]:
    try:
        return store.list()
    except StoreUnavailable as exc:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE_DETAIL) from exc
