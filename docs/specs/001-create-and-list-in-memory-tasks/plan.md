---
spec_id: 001-create-and-list-in-memory-tasks
shape: service-python
spec_hash: 092007116da8
summary: In-memory task store with POST /tasks (create) and GET /tasks (list)
tasks:
  - id: t1
    title: Add task models and thread-safe in-memory TaskStore
    files: [src/taskboard48_api/tasks/models.py, src/taskboard48_api/tasks/store.py, tests/test_task_store.py, tests/test_task_models.py]
    covers: [AC-001.2, AC-001.3, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Expose POST /tasks and GET /tasks and wire the router into the app
    files: [src/taskboard48_api/tasks/__init__.py, src/taskboard48_api/tasks/api.py, src/taskboard48_api/main.py, docs/project-notes.md]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
human_steps:
  - Keep the taskboard48-api component at 1 replica (no autoscaling) in the taskboard48-gitops system.yaml while spec 001 holds, because tasks live in process memory
---

# Plan — 001 Create and list in-memory tasks

See [design.md](design.md) for the contract and the decisions.

## t1 — Add task models and thread-safe in-memory TaskStore

**Files:** src/taskboard48_api/tasks/models.py, src/taskboard48_api/tasks/store.py, tests/test_task_store.py, tests/test_task_models.py
**Covers:** AC-001.2, AC-001.3, AC-001.5, AC-001.6, AC-001.7
**Goal:** Build the domain layer: request and response models that enforce the title and due-date rules, and a process-local store that keeps tasks in creation order under unique ids. It has no HTTP code. `tasks/__init__.py` belongs to t2, so this task imports by module path (`taskboard48_api.tasks.models`). Python 3 namespace packages allow that until t2 adds `__init__.py`.

**Implementation notes:**
- `models.py`: `TaskCreate` and `Task` follow the signatures in design.md. `title` is an `Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]`.
- `due_date`: a `field_validator(mode="before")` accepts `None` or a `str` that fully matches `^\d{4}-\d{2}-\d{2}$` and that `date.fromisoformat` parses. Anything else raises `ValueError`. Never rely on Pydantic's lax `date` parsing, which accepts ints and zero-time datetimes.
- `Task.due_date` is `date | None`. Pydantic serializes it as `"YYYY-MM-DD"` or `null`.
- `store.py`: `TaskStore` holds a `list[Task]` and a `threading.Lock`. `add(title, due_date)` creates `Task(id=str(uuid.uuid4()), ...)`, appends it and returns it. `list()` returns a copy, oldest first.
- Unit tests: trimming, the 200/201-character boundary, whitespace-only and non-string titles; valid, impossible (`2027-02-30`), wrongly formatted and datetime due dates, ints and `None`; store ordering, unique ids, a fresh store is empty.
- The code passes `mypy --strict` and ruff (through `devbox run quality`).

**Done when:** `tests/test_task_store.py` and `tests/test_task_models.py` pass, and `devbox run quality` is green. The HTTP acceptance tests still fail until t2.

## t2 — Expose POST /tasks and GET /tasks and wire the router into the app

**Files:** src/taskboard48_api/tasks/__init__.py, src/taskboard48_api/tasks/api.py, src/taskboard48_api/main.py, docs/project-notes.md
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** Put the store behind the HTTP contract in design.md and register the routes on the app, so that every acceptance test and the smoke tests pass.

**Implementation notes:**
- `api.py`: a module-level `_store = TaskStore()`. `get_task_store()` returns it. `router = APIRouter(tags=["tasks"])`.
- `POST /tasks` uses `status_code=201` and `response_model=Task`, and calls `store.add(body.title, body.due_date)`. Validation failures stay FastAPI's native 422; add no custom handler.
- `GET /tasks` uses `response_model=list[Task]` and returns `store.list()`.
- Endpoints are sync `def`, matching `main.py`. The store's lock makes the thread pool safe.
- `__init__.py` re-exports `router`, `TaskStore` and `get_task_store`, which are the test hooks named in design.md.
- `main.py`: `from .tasks import router as tasks_router` and `app.include_router(tasks_router)`. Leave health, ready, metrics and tracing unchanged.
- Log one structlog event per creation (`task_created`, with `task_id`). Never log the title.
- `docs/project-notes.md` (create it): record the deliberate single-worker, single-replica limit of spec 001's in-memory storage.

**Done when:** the acceptance tests for AC-001.1 to AC-001.7 pass, including the restart simulation through a fresh `TaskStore` override. `devbox run ci` is green.
