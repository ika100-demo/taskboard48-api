"""Acceptance tests for spec 001: create and list in-memory tasks."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taskboard48_api.main import app


@pytest.fixture()
def tasks_client() -> Iterator[TestClient]:
    from taskboard48_api.tasks import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _loc_names(response: Any, field: str) -> bool:
    return any(d.get("loc") == ["body", field] for d in response.json()["detail"])


def test_create_task_returns_201():  # AC-001.1
    from taskboard48_api.tasks import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        r = TestClient(app).post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-31"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], str) and body["id"]
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-31"


def test_create_without_due_date(tasks_client: TestClient):  # AC-001.2
    r = tasks_client.post("/tasks", json={"title": "Call Bob"})
    assert r.status_code == 201
    assert r.json()["due_date"] is None


def test_create_with_null_due_date(tasks_client: TestClient):  # AC-001.2
    r = tasks_client.post("/tasks", json={"title": "Call Bob", "due_date": None})
    assert r.status_code == 201
    assert r.json()["due_date"] is None


def test_list_returns_created_tasks_in_order(tasks_client: TestClient):  # AC-001.3
    created = [
        tasks_client.post("/tasks", json={"title": t, "due_date": d}).json()
        for t, d in [("first", "2027-01-31"), ("second", None), ("third", "2027-03-01")]
    ]
    r = tasks_client.get("/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert len({t["id"] for t in r.json()}) == 3


def test_list_empty(tasks_client: TestClient):  # AC-001.4
    r = tasks_client.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"due_date": "2027-01-31"},
        {"title": 5},
        {"title": None},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
        {"title": " " + "x" * 201 + " "},
    ],
)
def test_invalid_title_rejected(tasks_client: TestClient, body: dict):  # AC-001.5
    r = tasks_client.post("/tasks", json=body)
    assert r.status_code == 422
    assert _loc_names(r, "title")
    assert tasks_client.get("/tasks").json() == []


def test_title_boundaries_and_trim(tasks_client: TestClient):  # AC-001.5
    r = tasks_client.post("/tasks", json={"title": "  " + "x" * 200 + "  "})
    assert r.status_code == 201
    assert r.json()["title"] == "x" * 200


@pytest.mark.parametrize("due", ["31.01.2027", "2027-02-30", "2027-01-31T10:00:00"])
def test_invalid_due_date_rejected(tasks_client: TestClient, due: str):  # AC-001.6
    r = tasks_client.post("/tasks", json={"title": "ok", "due_date": due})
    assert r.status_code == 422
    assert _loc_names(r, "due_date")
    assert tasks_client.get("/tasks").json() == []


def test_restart_empties_list():  # AC-001.7
    from taskboard48_api.tasks import TaskStore, get_task_store

    client = TestClient(app)
    try:
        first = TaskStore()
        app.dependency_overrides[get_task_store] = lambda: first
        assert client.post("/tasks", json={"title": "keep?"}).status_code == 201
        assert len(client.get("/tasks").json()) == 1
        second = TaskStore()
        app.dependency_overrides[get_task_store] = lambda: second
        r = client.get("/tasks")
        assert r.status_code == 200
        assert r.json() == []
    finally:
        app.dependency_overrides.clear()
