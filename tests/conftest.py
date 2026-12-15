"""Shared pytest fixtures."""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from taskboard48_api.main import app
from taskboard48_api.tasks.api import get_task_store
from taskboard48_api.tasks.postgres import PostgresTaskStore


@pytest.fixture()
def client() -> TestClient:
    """A TestClient for the FastAPI application."""
    return TestClient(app)


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """The DSN of a throwaway Postgres: TEST_DATABASE_URL, else a testcontainers container."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    try:
        from testcontainers.postgres import PostgresContainer

        container = PostgresContainer("postgres:16-alpine", driver=None)
        container.start()
    except Exception as exc:
        pytest.fail(
            "No test database: set TEST_DATABASE_URL or make Docker available for "
            f"testcontainers ({type(exc).__name__}: {exc})",
            pytrace=False,
        )
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


@pytest.fixture()
def pg_store(postgres_url: str) -> Iterator[PostgresTaskStore]:
    """A PostgresTaskStore with the schema created and `tasks` truncated, set as the override."""
    store = PostgresTaskStore(postgres_url)
    store.ensure_schema()
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("TRUNCATE tasks")
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        yield store
    finally:
        app.dependency_overrides.pop(get_task_store, None)
        store.close()
