---
spec_id: 002-persistent-tasks-in-postgres
shape: service-python
spec_hash: 8d72ab14436a
summary: Store tasks in Postgres (psycopg 3 + pool) with 503 on outage and a database-aware readiness probe
tasks:
  - id: t1
    title: Add psycopg, psycopg-pool and testcontainers dependencies
    files: [pyproject.toml, uv.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Add PostgresTaskStore, the TaskRepository protocol and the test database fixtures
    files: [src/taskboard48_api/tasks/store.py, src/taskboard48_api/tasks/postgres.py, tests/conftest.py, tests/test_task_postgres.py]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Serve tasks and readiness from Postgres, answer 503 on outage
    files: [src/taskboard48_api/tasks/api.py, src/taskboard48_api/tasks/__init__.py, src/taskboard48_api/main.py, tests/conftest.py, tests/test_health.py, docs/env-vars.md, docs/project-notes.md]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 002 Persistent tasks in Postgres

See [design.md](design.md) for the contract, the test hooks and the decisions. Levels: t1 → t2 → t3 (each builds on the previous one, so nothing runs in parallel).

## t1 — Add psycopg, psycopg-pool and testcontainers dependencies

**Files:** pyproject.toml, uv.lock
**Covers:** none
**Goal:** Make the packages the later tasks import available, so the build installs them before any test imports them.

**Implementation notes:**
- Runtime `dependencies`: `psycopg[binary]>=3.2`, `psycopg-pool>=3.2` (3.2 brings `ConnectionPool.check_connection`).
- `dev` extra: `testcontainers[postgres]>=4.8`.
- Regenerate `uv.lock` (locked resolution; never `pip` or `uv add`); `devbox run audit` must stay green.

**Done when:** `uv.lock` matches `pyproject.toml`, `devbox run audit` and `devbox run quality` pass, and the existing test suite still passes.

## t2 — Add PostgresTaskStore, the TaskRepository protocol and the test database fixtures

**Files:** src/taskboard48_api/tasks/store.py, src/taskboard48_api/tasks/postgres.py, tests/conftest.py, tests/test_task_postgres.py
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.5
**Goal:** Build the storage layer of design.md: a Postgres-backed store with the same interface as the in-memory one, its schema, timeouts and error mapping, plus the fixtures that give tests a throwaway database. No HTTP wiring yet.

**Implementation notes:**
- `store.py`: add `StoreUnavailable(Exception)` and `TaskRepository(Protocol)` (`add`, `list`, `ping`); the in-memory `TaskStore` gains `ping() -> None` and otherwise stays as is.
- `postgres.py`: `PostgresTaskStore(dsn: str | None)` per design.md signatures. Constructor does no I/O. A lazily created `ConnectionPool(dsn, min_size=1, max_size=5, timeout=3.0, open=False, check=ConnectionPool.check_connection, kwargs={"connect_timeout": 3, "options": "-c statement_timeout=3000"})`, opened with `open(wait=False)` under a lock on first use.
- `ensure_schema()`: one transaction, `SELECT pg_advisory_xact_lock(<fixed bigint>)` then `CREATE TABLE IF NOT EXISTS tasks (...)` as in design.md `## Data`. `add`/`list` call it once per store (flag + lock); a failure leaves the flag unset so the next call retries.
- `add`: uuid4 id, `INSERT ... RETURNING id, title, due_date` inside `with pool.connection() as conn:`; `list`: `SELECT id, title, due_date FROM tasks ORDER BY created_at, seq`.
- `ping`: `pool.connection(timeout=1.0)`, `SET LOCAL statement_timeout = '1s'`, `SELECT 1`.
- Map `psycopg.OperationalError`, `psycopg.InterfaceError`, `psycopg.errors.QueryCanceled`, `psycopg_pool.PoolTimeout`, `psycopg_pool.PoolClosed` to `StoreUnavailable`; `dsn is None` raises `StoreUnavailable` from every call. Log `task_store_unavailable` (structlog, exception class name only; never the DSN or a title).
- `close()`: close the pool if it was opened.
- `tests/conftest.py`: keep `client`; add session fixture `postgres_url` (`TEST_DATABASE_URL` if set, else `testcontainers.postgres.PostgresContainer("postgres:16-alpine")` with the psycopg (`postgresql://`) URL; `pytest.fail` with a clear message when neither works, never skip) and function fixture `pg_store` exactly as design.md "Test hooks" describes (schema created, `TRUNCATE tasks`, override set, store closed and overrides cleared after).
- `tests/test_task_postgres.py`: store-level tests against `postgres_url`: empty list, order and unique ids, values survive a new store on the same DSN, two stores see each other's tasks, `OutageProxy` cut makes `add`/`list`/`ping` raise `StoreUnavailable` within 5 s and stores nothing, restore makes them work again, `dsn=None` raises.
- `mypy --strict` clean (`devbox run quality`).

**Done when:** `tests/test_task_postgres.py`, `tests/test_task_store.py` and the existing suite pass, and `devbox run quality` is green. The HTTP acceptance tests for spec 002 still fail until t3.

## t3 — Serve tasks and readiness from Postgres, answer 503 on outage

**Files:** src/taskboard48_api/tasks/api.py, src/taskboard48_api/tasks/__init__.py, src/taskboard48_api/main.py, tests/conftest.py, tests/test_health.py, docs/env-vars.md, docs/project-notes.md
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6
**Goal:** Put the Postgres store behind the unchanged HTTP contract, add the 503 path and the database-aware `/ready`, and keep the contract check and the skeleton tests green.

**Implementation notes:**
- `api.py`: replace `_store = TaskStore()` with a lazily created module-level `PostgresTaskStore(os.environ.get("DATABASE_URL"))`; `get_task_store() -> TaskRepository` never raises or connects. Both endpoints catch `StoreUnavailable` and raise `HTTPException(503, detail="Task storage is unavailable, please try again")`. Keep the `task_created` log; no custom 422 handler.
- `__init__.py`: re-export `router`, `TaskStore`, `PostgresTaskStore`, `TaskRepository`, `StoreUnavailable`, `get_task_store`.
- `main.py`: add a lifespan that calls `get_task_store()` and, when it is a `PostgresTaskStore`, runs `ensure_schema()` best-effort (catch `StoreUnavailable`, log, continue) and `close()` on shutdown. `/ready` takes `store: Annotated[TaskRepository, Depends(get_task_store)]`, calls `ping()`, answers `200 {"status": "ready"}` or `503 {"detail": "database unavailable"}`. `/health`, `/ping`, `/metrics`, tracing unchanged.
- `tests/conftest.py`: override `contract_send` so it posts through `TestClient(app)` with `get_task_store` overridden by a clean `PostgresTaskStore(postgres_url)` (reuse `pg_store`); `contract_base` stays the default.
- `tests/test_health.py`: `test_ready_returns_ready` overrides `get_task_store` with an in-memory `TaskStore()`; add a test with a store whose `ping` raises `StoreUnavailable` expecting 503. Clear overrides after each.
- `docs/env-vars.md`: add a `Database` section with `DATABASE_URL` (required, no default; example `postgresql://<host>:5432/<db>`, no credentials in the example) and the fixed timeouts.
- `docs/project-notes.md`: replace the in-memory single-worker/single-replica note with: tasks live in Postgres (spec 002), several workers and replicas are supported, the service creates its table on start.

**Done when:** the acceptance tests for AC-002.1 to AC-002.6, the spec-001 acceptance tests that remain active, `tests/test_contract.py` and `tests/test_health.py` pass, and `devbox run ci` is green.
