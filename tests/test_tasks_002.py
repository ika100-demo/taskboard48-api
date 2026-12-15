"""Acceptance tests for spec 002: persistent tasks in Postgres.

The Postgres store (`PostgresTaskStore`) and the `postgres_url` fixture are built by later
tasks; both are resolved lazily so that these tests fail on the missing behaviour.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taskboard48_api.main import app

TITLE_ERROR_TYPES = {"missing", "string_type", "string_too_short", "string_too_long"}


@pytest.fixture()
def db_url(request: pytest.FixtureRequest) -> str:
    from taskboard48_api.tasks import PostgresTaskStore  # noqa: F401  (missing until built)

    try:
        return str(request.getfixturevalue("postgres_url"))
    except pytest.FixtureLookupError:
        pytest.fail("fixture postgres_url is missing (tests/conftest.py, spec 002)")


@pytest.fixture()
def make_store(db_url: str) -> Iterator[Callable[[str | None], Any]]:
    """Build PostgresTaskStore objects on the test database; the table starts empty."""
    import psycopg

    from taskboard48_api.tasks import PostgresTaskStore

    opened: list[Any] = []

    def make(url: str | None = None) -> Any:
        store = PostgresTaskStore(url or db_url)
        opened.append(store)
        return store

    clean = PostgresTaskStore(db_url)
    clean.ensure_schema()
    clean.close()
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("TRUNCATE tasks")
    try:
        yield make
    finally:
        app.dependency_overrides.clear()
        for store in opened:
            store.close()


def _use(store: Any) -> TestClient:
    from taskboard48_api.tasks import get_task_store

    app.dependency_overrides[get_task_store] = lambda: store
    return TestClient(app)


@pytest.fixture()
def pg_client(make_store: Callable[[str | None], Any]) -> TestClient:
    return _use(make_store(None))


def _loc_names(response: Any, field: str) -> bool:
    return any(d.get("loc") == ["body", field] for d in response.json()["detail"])


# AC-002.1


def test_tasks_survive_restart_same_id_title_due_date_in_order(
    make_store: Callable[[str | None], Any],
):  # AC-002.1
    first = make_store(None)
    client = _use(first)
    created = [
        client.post("/tasks", json={"title": t, "due_date": d}).json()
        for t, d in [("first", "2027-01-31"), ("second", None), ("third", "2027-03-01")]
    ]
    assert all(c["id"] for c in created)
    first.close()

    second = make_store(None)  # a new process: new store object, same database
    client = _use(second)
    r = client.get("/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert [t["title"] for t in r.json()] == ["first", "second", "third"]


def test_many_tasks_keep_creation_order(pg_client: TestClient):  # AC-002.1
    titles = [f"task-{i:02d}" for i in range(25)]
    for t in titles:
        assert pg_client.post("/tasks", json={"title": t}).status_code == 201
    assert [t["title"] for t in pg_client.get("/tasks").json()] == titles


# AC-002.2


def test_list_empty_database(pg_client: TestClient):  # AC-002.2
    r = pg_client.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []


# AC-002.3


def test_two_instances_share_tasks(make_store: Callable[[str | None], Any]):  # AC-002.3
    a, b = make_store(None), make_store(None)
    created = _use(a).post("/tasks", json={"title": "via a", "due_date": "2027-05-05"}).json()
    from_b = _use(b).get("/tasks")
    assert from_b.status_code == 200
    assert created in from_b.json()
    from_a = _use(a).get("/tasks")
    assert created in from_a.json()

    created_b = _use(b).post("/tasks", json={"title": "via b"}).json()
    assert [t["id"] for t in _use(a).get("/tasks").json()] == [created["id"], created_b["id"]]
    assert [t["id"] for t in _use(b).get("/tasks").json()] == [created["id"], created_b["id"]]


# AC-002.4 / AC-002.5


@pytest.fixture()
def outage(
    db_url: str, make_store: Callable[[str | None], Any]
) -> Iterator[tuple[Any, TestClient, Any]]:
    from scripts.outage_proxy import OutageProxy

    with OutageProxy.for_url(db_url) as proxy:
        store = make_store(proxy.url)
        yield proxy, _use(store), store


def _timed(call: Callable[[], Any]) -> tuple[Any, float]:
    start = time.monotonic()
    response = call()
    return response, time.monotonic() - start


def _assert_503_detail(response: Any) -> None:
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert isinstance(detail, str) and detail.strip()


def test_database_down_answers_503(outage: tuple[Any, TestClient, Any]):  # AC-002.4
    proxy, client, _ = outage
    assert client.get("/ready").status_code == 200
    proxy.cut()

    r, elapsed = _timed(lambda: client.post("/tasks", json={"title": "lost"}))
    _assert_503_detail(r)
    assert elapsed < 5

    r, elapsed = _timed(lambda: client.get("/tasks"))
    _assert_503_detail(r)
    assert elapsed < 5

    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200


def test_ready_503_and_health_200_without_database_url():  # AC-002.4
    from taskboard48_api.tasks import PostgresTaskStore

    client = _use(PostgresTaskStore(None))
    try:
        assert client.get("/ready").status_code == 503
        assert client.get("/health").status_code == 200
        _assert_503_detail(client.get("/tasks"))
        _assert_503_detail(client.post("/tasks", json={"title": "x"}))
    finally:
        app.dependency_overrides.clear()


def test_failed_post_leaves_no_task_after_recovery(
    outage: tuple[Any, TestClient, Any],
):  # AC-002.5
    proxy, client, _ = outage
    assert client.post("/tasks", json={"title": "kept"}).status_code == 201
    proxy.cut()
    _assert_503_detail(client.post("/tasks", json={"title": "failed-while-down"}))
    _assert_503_detail(client.get("/tasks"))
    proxy.restore()

    deadline = time.monotonic() + 10
    ready = client.get("/ready")
    while ready.status_code != 200 and time.monotonic() < deadline:
        time.sleep(0.2)
        ready = client.get("/ready")
    assert ready.status_code == 200
    r = client.get("/tasks")
    assert r.status_code == 200
    assert [t["title"] for t in r.json()] == ["kept"]
    # the service works again for writes
    assert client.post("/tasks", json={"title": "after"}).status_code == 201
    assert [t["title"] for t in client.get("/tasks").json()] == ["kept", "after"]


# AC-002.6


def test_create_returns_201_with_body(pg_client: TestClient):  # AC-002.6
    r = pg_client.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-31"})
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], str) and body["id"]
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-31"
    assert pg_client.get("/tasks").json() == [body]


def test_create_without_or_null_due_date(pg_client: TestClient):  # AC-002.6
    for payload in ({"title": "a"}, {"title": "b", "due_date": None}):
        r = pg_client.post("/tasks", json=payload)
        assert r.status_code == 201
        assert r.json()["due_date"] is None


def test_title_trimmed_and_boundary(pg_client: TestClient):  # AC-002.6
    r = pg_client.post("/tasks", json={"title": "  " + "x" * 200 + "  "})
    assert r.status_code == 201
    assert r.json()["title"] == "x" * 200
    assert pg_client.get("/tasks").json()[0]["title"] == "x" * 200


@pytest.mark.parametrize(
    ("body", "error_type"),
    [
        ({}, "missing"),
        ({"due_date": "2027-01-31"}, "missing"),
        ({"title": 5}, "string_type"),
        ({"title": None}, "string_type"),
        ({"title": ""}, "string_too_short"),
        ({"title": "   "}, "string_too_short"),
        ({"title": "x" * 201}, "string_too_long"),
        ({"title": " " + "x" * 201 + " "}, "string_too_long"),
    ],
)
def test_invalid_title_rejected_nothing_stored(
    pg_client: TestClient, body: dict, error_type: str
):  # AC-002.6
    r = pg_client.post("/tasks", json=body)
    assert r.status_code == 422
    assert _loc_names(r, "title")
    types = {d["type"] for d in r.json()["detail"] if d["loc"] == ["body", "title"]}
    assert types <= TITLE_ERROR_TYPES
    assert error_type in types
    assert pg_client.get("/tasks").json() == []


@pytest.mark.parametrize("due", ["31.01.2027", "2027-02-30", "2027-01-31T10:00:00"])
def test_invalid_due_date_rejected_nothing_stored(pg_client: TestClient, due: str):  # AC-002.6
    r = pg_client.post("/tasks", json={"title": "ok", "due_date": due})
    assert r.status_code == 422
    assert _loc_names(r, "due_date")
    assert pg_client.get("/tasks").json() == []


def test_invalid_request_answers_422_while_database_down(
    outage: tuple[Any, TestClient, Any],
):  # AC-002.6
    proxy, client, _ = outage
    proxy.cut()
    r = client.post("/tasks", json={"title": ""})
    assert r.status_code == 422
    assert _loc_names(r, "title")
