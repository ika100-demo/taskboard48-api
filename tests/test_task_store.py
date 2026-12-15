from datetime import date

from taskboard48_api.tasks.store import TaskStore


def test_fresh_store_is_empty() -> None:
    assert TaskStore().list() == []


def test_order_and_unique_ids() -> None:
    store = TaskStore()
    a = store.add("a", None)
    b = store.add("b", date(2027, 1, 31))
    c = store.add("a", None)
    assert store.list() == [a, b, c]
    assert len({a.id, b.id, c.id}) == 3
    assert b.due_date == date(2027, 1, 31)


def test_list_returns_copy() -> None:
    store = TaskStore()
    store.add("a", None)
    store.list().clear()
    assert len(store.list()) == 1
