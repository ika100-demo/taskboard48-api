"""HTTP endpoints for tasks (spec 001, in-memory storage)."""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends

from taskboard48_api.tasks.models import Task, TaskCreate
from taskboard48_api.tasks.store import TaskStore

logger = structlog.get_logger(__name__)

_store = TaskStore()

router = APIRouter(tags=["tasks"])


def get_task_store() -> TaskStore:
    return _store


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: Annotated[TaskStore, Depends(get_task_store)]) -> Task:
    task = store.add(body.title, body.due_date)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskStore, Depends(get_task_store)]) -> list[Task]:
    return store.list()
