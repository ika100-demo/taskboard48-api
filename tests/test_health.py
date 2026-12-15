"""Smoke tests for health/ready/ping endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient

from taskboard48_api.main import app
from taskboard48_api.tasks import StoreUnavailable, TaskStore, get_task_store
from taskboard48_api.tasks.models import Task


@pytest.fixture(autouse=True)
def _clear_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.pop(get_task_store, None)


class _DownStore:
    def add(self, title: str, due_date: date | None) -> Task:
        raise StoreUnavailable("down")

    def list(self) -> list[Task]:
        raise StoreUnavailable("down")

    def ping(self) -> None:
        raise StoreUnavailable("down")


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_returns_ready(client: TestClient) -> None:
    app.dependency_overrides[get_task_store] = lambda: TaskStore()
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_returns_503_when_store_unavailable(client: TestClient) -> None:
    app.dependency_overrides[get_task_store] = lambda: _DownStore()
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}


def test_ping_returns_project_name(client: TestClient) -> None:
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {"pong": "taskboard48-api"}
