# Design — 002 Persistent tasks in Postgres

## Decisions

- **Driver: psycopg 3 (`psycopg[binary]`) with `psycopg_pool.ConnectionPool`, plain SQL, sync.** The endpoints stay sync `def`, as in spec 001 and `main.py`, so a sync pool fits FastAPI's thread pool without an async rewrite. Two statements and one table need no ORM. The binary extra ships libpq in the wheel, so the slim runtime image needs no apt package. ADR: pending. Create it with `cplat adr add postgres-task-storage --decision "Tasks are stored in Postgres through psycopg 3 and psycopg_pool with plain SQL; the service creates its schema itself, no migration tool"` (this architect run had no shell to run `cplat`).
- **The service creates its schema; there is no migration tool** (spec note). `ensure_schema()` runs `CREATE TABLE IF NOT EXISTS` in a transaction that first takes `pg_advisory_xact_lock(<fixed key>)`. The lock is needed because two replicas that start at once race on `CREATE TABLE IF NOT EXISTS` (duplicate `pg_type` entry). It runs best-effort in the app lifespan at startup. A store also runs it once before its first `add` or `list`, guarded by a flag and a lock. Lazy creation is needed because `TestClient(app)` without `with` runs no lifespan, and because the database may be down at startup. A failure at startup is logged and never fatal: the process must start and answer `/health` 200 while the database is down (AC-002.4).
- **Order = `created_at` then `seq`** (spec note): a `created_at timestamptz DEFAULT now()` column plus a `bigint GENERATED ALWAYS AS IDENTITY` column, read with `ORDER BY created_at, seq`. Tasks with equal timestamps keep their insertion order (AC-002.1).
- **`id` stays `str(uuid.uuid4())`**. Python generates it before the insert, and it is stored as `text UNIQUE`. It is opaque and stable across restarts and instances (AC-002.1, AC-002.3).
- **Store abstraction.** `tasks/store.py` gains a `TaskRepository` `Protocol` (`add`, `list`, `ping`) and the exception `StoreUnavailable`. The new `PostgresTaskStore` implements the protocol. The in-memory `TaskStore` stays, gains a no-op `ping()`, and becomes the in-process test double. The spec-001 acceptance tests and `tests/test_task_store.py` override `get_task_store` with it, and coders do not edit acceptance tests. It is never wired in as the production default again.
- **`get_task_store()` never raises and never connects.** It returns a process-wide `PostgresTaskStore`, built lazily from `DATABASE_URL`, whose pool opens on first use. FastAPI therefore always validates the body first: an invalid request answers 422 and never touches the database (AC-002.6), even while the database is down. Without `DATABASE_URL`, every store call raises `StoreUnavailable` (503, ready 503) and the service logs `database_url_missing` once. The app still imports, so `TestClient(app)` works in tests without a database.
- **Every database failure maps to `StoreUnavailable`**: `psycopg.OperationalError`, `psycopg.InterfaceError`, `psycopg.errors.QueryCanceled` (statement timeout), `psycopg_pool.PoolTimeout` and `PoolClosed`. `api.py` catches it and raises `HTTPException(503, detail="Task storage is unavailable, please try again")`. The log event `task_store_unavailable` carries only the exception class name, never the DSN or the title.
- **Timeouts (plan `## Timeouts`)**: the connection kwargs are `connect_timeout=3` and `options="-c statement_timeout=3000"`, and the pool waits at most `timeout=3.0` in `getconn`. A request waits at most 3 s for a connection, so its 503 comes well within 5 s (AC-002.4). The pool uses `min_size=1`, `max_size=5` and `check=ConnectionPool.check_connection`. The check discards a connection broken during an outage at checkout, so the first request after recovery succeeds (AC-002.5). The pool is created with `open=False` and opened with `open(wait=False)`, so an unreachable database never blocks startup.
- **Writes are atomic**: each is one `INSERT ... RETURNING` inside `with pool.connection() as conn:`, which commits on exit and rolls back on any exception. A failed request stores nothing (AC-002.5, AC-002.6). Known limit: if the connection drops after the server commits but before the client sees the commit, the API answers 503 for a task that was stored. The contract forbids the web to retry, so this needs no handling now.
- **`/ready`** calls `store.ping()`. It takes a connection with `pool.connection(timeout=1.0)`, then runs `SET LOCAL statement_timeout = '1s'; SELECT 1`. Any failure answers 503 (AC-002.4, AC-002.5). `/health` stays independent of the database.
- **Test database**: `tests/conftest.py` provides `postgres_url`. It uses `TEST_DATABASE_URL` when set, else a session-scoped `testcontainers` Postgres (Docker runs on `ubuntu-latest`). With neither, the fixture fails with a clear message. It never skips, because a skip would hide AC-002.1 to AC-002.5. The skeleton `ci.yml` stays unedited, because updates overwrite it.
- **Contract check**: `tests/conftest.py` overrides `contract_send` to run the app against a clean Postgres store. The default `TestClient(app)` would answer 503 on the accepted cases, now that storage needs a database.
- **The single-replica limit ends**: the note in `docs/project-notes.md` is replaced. The system already sets `replicas: 2` in dev and provides `DATABASE_URL` (spec "Provided by the system"), so the plan has no gitops task.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard48_api/tasks/store.py` | `TaskRepository` protocol, `StoreUnavailable`; in-memory `TaskStore` gains `ping()` | changed |
| `src/taskboard48_api/tasks/postgres.py` | `PostgresTaskStore`: lazy pool, `ensure_schema`, `add`, `list`, `ping`, `close`; error mapping | new |
| `src/taskboard48_api/tasks/api.py` | `get_task_store()` returns the Postgres singleton; 503 on `StoreUnavailable` | changed |
| `src/taskboard48_api/tasks/__init__.py` | re-exports `router`, `TaskStore`, `PostgresTaskStore`, `TaskRepository`, `StoreUnavailable`, `get_task_store` | changed |
| `src/taskboard48_api/main.py` | lifespan (best-effort `ensure_schema`, `close` on shutdown); `/ready` uses `ping()` | changed |
| `tests/conftest.py` | `postgres_url`, `pg_store` fixtures; `contract_send` override | changed |

Signatures (no production code):

```python
# store.py
class StoreUnavailable(Exception): ...

class TaskRepository(Protocol):
    def add(self, title: str, due_date: date | None) -> Task: ...   # raises StoreUnavailable
    def list(self) -> list[Task]: ...                               # oldest first; raises StoreUnavailable
    def ping(self) -> None: ...                                     # raises StoreUnavailable

class TaskStore:            # in-memory test double, unchanged plus:
    def ping(self) -> None: ...   # always succeeds

# postgres.py
CONNECT_TIMEOUT_S = 3; STATEMENT_TIMEOUT_MS = 3000; POOL_TIMEOUT_S = 3.0; READY_TIMEOUT_S = 1.0

class PostgresTaskStore:
    def __init__(self, dsn: str | None) -> None: ...   # no I/O; dsn None -> every call raises StoreUnavailable
    def ensure_schema(self) -> None: ...               # idempotent, advisory-locked
    def add(self, title: str, due_date: date | None) -> Task: ...
    def list(self) -> list[Task]: ...
    def ping(self) -> None: ...
    def close(self) -> None: ...                       # closes the pool if open

# api.py
def get_task_store() -> TaskRepository: ...   # PostgresTaskStore(os.environ.get("DATABASE_URL")), created once
```

## Contract

The success and 422 paths are unchanged from spec 001 (AC-002.6); see the [001 design](../001-create-and-list-in-memory-tasks/design.md#contract). These additions are binding:

**`POST /tasks`**
- `201` `{"id": str, "title": str, "due_date": "YYYY-MM-DD" | null}`. The task is committed before the response is sent.
- `422` with FastAPI's native body `{"detail": [{"loc": ["body", "<field>"], "type": str, "msg": str, ...}]}`. `type` for `title` is `missing`, `string_type`, `string_too_short` or `string_too_long`; for `due_date` it is `value_error`. Nothing is stored and the database is not contacted.
- `503` `{"detail": "Task storage is unavailable, please try again"}` within 5 s when the database cannot be reached or a timeout is hit. Nothing is stored (AC-002.4, AC-002.5).

**`GET /tasks`**
- `200` with a JSON array of every task, `ORDER BY created_at, seq` (oldest first); `[]` when the table is empty (AC-002.1, AC-002.2, AC-002.3).
- `503` `{"detail": "Task storage is unavailable, please try again"}` within 5 s (AC-002.4).

**`GET /ready`**: `200 {"status": "ready"}` when `SELECT 1` answers within 1 s, else `503 {"detail": "database unavailable"}` (AC-002.4, AC-002.5).

**`GET /health`**: `200 {"status": "ok"}`; it never touches the database (AC-002.4).

**Environment**: `DATABASE_URL` is required in deployment. It is a libpq URL such as `postgresql://<host>:5432/<db>`, with the credentials supplied by the platform secret. The service does not read the `PG*` variables.

**Test hooks** (the testers write against these names):
- Fixture `postgres_url` (session): the DSN of a throwaway Postgres.
- Fixture `pg_store` (function): a `PostgresTaskStore(postgres_url)` with the schema created and `tasks` truncated, set as `app.dependency_overrides[get_task_store]`. Afterwards the store is closed and the override cleared.
- Restart (AC-002.1): create tasks through one `PostgresTaskStore(postgres_url)` and close it. Point the override at a new `PostgresTaskStore(postgres_url)`, then call `GET /tasks`.
- Two instances (AC-002.3): two `PostgresTaskStore(postgres_url)` objects. Switch the override between them from call to call, or give each its own `TestClient` and override.
- Outage (AC-002.4, AC-002.5): `from scripts.outage_proxy import OutageProxy`, then `OutageProxy.for_url(postgres_url)` and `PostgresTaskStore(proxy.url)`. After `proxy.cut()`, assert 503 for POST, GET and `/ready` with elapsed time under 5 s, and `/health` 200. After `proxy.restore()`, assert `/ready` 200 and that `GET /tasks` lacks the failed title. `/ready` reads the store through `get_task_store`, so the same override applies.
- Smoke: a read-only `GET /ready` 200 check is valid in staging and prod. Smoke tests that create tasks stay `@pytest.mark.writes` with `smoke-<uuid>` titles.

## Data

Table `tasks`, created by `ensure_schema()`:

| column | type | notes |
|---|---|---|
| `seq` | `bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY` | tie-breaker for order |
| `id` | `text NOT NULL UNIQUE` | uuid4 string from the service |
| `title` | `text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200)` | trimmed by the model before insert |
| `due_date` | `date NULL` | |
| `created_at` | `timestamptz NOT NULL DEFAULT now()` | |

There is no existing data to migrate, because spec 001 kept tasks in memory.
