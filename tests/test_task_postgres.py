"""Store-level tests of PostgresTaskStore against a real Postgres (spec 002)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import date

import pytest

from scripts.outage_proxy import OutageProxy
from taskboard48_api.tasks.postgres import PostgresTaskStore
from taskboard48_api.tasks.store import StoreUnavailable


@pytest.fixture()
def proxy(postgres_url: str) -> Iterator[OutageProxy]:
    with OutageProxy.for_url(postgres_url) as p:
        yield p


def test_empty_database_lists_nothing(pg_store: PostgresTaskStore) -> None:
    assert pg_store.list() == []


def test_add_returns_the_task_and_list_is_oldest_first(pg_store: PostgresTaskStore) -> None:
    titles = [f"t{i}" for i in range(10)]
    added = [pg_store.add(t, date(2030, 1, 2) if i % 2 else None) for i, t in enumerate(titles)]
    listed = pg_store.list()
    assert [t.title for t in listed] == titles
    assert listed == added
    assert len({t.id for t in listed}) == len(titles)
    assert listed[1].due_date == date(2030, 1, 2)
    assert listed[0].due_date is None


def test_tasks_survive_a_new_store_on_the_same_dsn(
    pg_store: PostgresTaskStore, postgres_url: str
) -> None:
    first = pg_store.add("keep me", date(2031, 5, 6))
    second = pg_store.add("me too", None)
    pg_store.close()
    restarted = PostgresTaskStore(postgres_url)
    try:
        assert restarted.list() == [first, second]
    finally:
        restarted.close()


def test_two_stores_share_tasks(pg_store: PostgresTaskStore, postgres_url: str) -> None:
    other = PostgresTaskStore(postgres_url)
    try:
        a = pg_store.add("from a", None)
        b = other.add("from b", None)
        assert pg_store.list() == [a, b]
        assert other.list() == [a, b]
    finally:
        other.close()


def test_ensure_schema_is_idempotent(pg_store: PostgresTaskStore) -> None:
    pg_store.add("x", None)
    pg_store.ensure_schema()
    assert [t.title for t in pg_store.list()] == ["x"]


def test_missing_dsn_raises_store_unavailable() -> None:
    store = PostgresTaskStore(None)
    with pytest.raises(StoreUnavailable):
        store.add("x", None)
    with pytest.raises(StoreUnavailable):
        store.list()
    with pytest.raises(StoreUnavailable):
        store.ping()
    store.close()


def test_ping_succeeds_with_a_database(pg_store: PostgresTaskStore) -> None:
    pg_store.ping()


def test_outage_raises_within_five_seconds_and_stores_nothing(
    pg_store: PostgresTaskStore, proxy: OutageProxy
) -> None:
    store = PostgresTaskStore(proxy.url)
    try:
        kept = store.add("before", None)
        proxy.cut()
        for call in (
            lambda: store.add("during", None),
            store.list,
            store.ping,
        ):
            start = time.monotonic()
            with pytest.raises(StoreUnavailable):
                call()
            assert time.monotonic() - start < 5
        proxy.restore()
        store.ping()
        assert store.list() == [kept]
        assert pg_store.list() == [kept]
    finally:
        store.close()


def test_store_recovers_after_restore(pg_store: PostgresTaskStore, proxy: OutageProxy) -> None:
    store = PostgresTaskStore(proxy.url)
    try:
        store.add("one", None)
        proxy.cut()
        with pytest.raises(StoreUnavailable):
            store.list()
        proxy.restore()
        two = store.add("two", None)
        assert [t.title for t in store.list()] == ["one", "two"]
        assert store.list()[-1] == two
    finally:
        store.close()
