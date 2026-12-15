"""Task storage interface and the process-local in-memory store (test double)."""

import threading
import uuid
from datetime import date
from typing import Protocol

from taskboard48_api.tasks.models import Task


class StoreUnavailable(Exception):  # noqa: N818  (name fixed by design.md and the acceptance tests)
    """The task storage cannot be reached or timed out."""


class TaskRepository(Protocol):
    def add(self, title: str, due_date: date | None) -> Task: ...

    def list(self) -> list[Task]: ...

    def ping(self) -> None: ...


class TaskStore:
    def __init__(self) -> None:
        self._tasks: list[Task] = []
        self._lock = threading.Lock()

    def add(self, title: str, due_date: date | None) -> Task:
        task = Task(id=str(uuid.uuid4()), title=title, due_date=due_date)
        with self._lock:
            self._tasks.append(task)
        return task

    def list(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)

    def ping(self) -> None:
        """Always succeeds: memory is always available."""
