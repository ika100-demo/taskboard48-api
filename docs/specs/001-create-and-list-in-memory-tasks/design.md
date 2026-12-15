# Design — 001 Create and list in-memory tasks

## Decisions

- Tasks live in a `TaskStore` object in process memory (a list guarded by a `threading.Lock`), not in module-level globals. FastAPI runs sync endpoints in a thread pool, so the lock keeps appends and reads consistent. The list order is creation order, so `GET /tasks` needs no sorting (AC-001.3).
- Endpoints get the store through the FastAPI dependency `get_task_store()`. It returns the single process-wide instance. Tests swap it with `app.dependency_overrides[get_task_store] = lambda: store` using a fresh `TaskStore()`. That isolates tests from each other and simulates a restart (AC-001.4, AC-001.7) without reloading modules.
- `id` is `str(uuid.uuid4())`: opaque, non-empty and unique without a counter (A3, AC-001.1, AC-001.3).
- Validation uses Pydantic v2 with strict types, because lax mode would accept inputs the spec rejects:
  - `title` is a strict string (no int-to-str coercion), stripped, then 1–200 characters (A4, AC-001.5).
  - `due_date` uses a `mode="before"` validator. It accepts only `None` or a `str` matching `^\d{4}-\d{2}-\d{2}$` that `date.fromisoformat` parses. Plain Pydantic `date` would accept Unix-timestamp ints and zero-time datetime strings such as `"2027-01-31T00:00:00"`, which AC-001.6 rejects. The validator rejects `"2027-02-30"`, `"31.01.2027"`, `"2027-01-31T10:00:00"` and non-strings.
- Errors use FastAPI's native 422 body (A2). No custom exception handler.
- Unknown body fields are ignored (Pydantic's default `extra="ignore"`, A7).
- The service runs with one uvicorn worker, which is the Dockerfile's `CMD` default; this design keeps that. One replica is a deployment matter; see the plan's `human_steps`. The plan has no gitops task: a new component already defaults to 1 replica, so system.yaml needs no change unless someone raised it.
- No ADR: in-memory storage is temporary, and the durable-storage spec will make the lasting storage decision.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard48_api/tasks/__init__.py` | package; re-exports `router`, `TaskStore`, `get_task_store` | new |
| `src/taskboard48_api/tasks/models.py` | `TaskCreate` (request), `Task` (response) Pydantic models and validation | new |
| `src/taskboard48_api/tasks/store.py` | `TaskStore`: `add(title, due_date) -> Task`, `list() -> list[Task]` (a copy, oldest first), thread-safe | new |
| `src/taskboard48_api/tasks/api.py` | `APIRouter` with `POST /tasks` and `GET /tasks`, `get_task_store()` dependency | new |
| `src/taskboard48_api/main.py` | `app.include_router(tasks.router)` | changed |

Signatures (no production code):

```python
# models.py
Title = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]

class TaskCreate(BaseModel):
    title: Title
    due_date: date | None = None      # field_validator("due_date", mode="before"): None | str ^\d{4}-\d{2}-\d{2}$ parsed by date.fromisoformat, else ValueError

class Task(BaseModel):
    id: str
    title: str
    due_date: date | None             # serialized as "YYYY-MM-DD" or null

# store.py
class TaskStore:
    def add(self, title: str, due_date: date | None) -> Task: ...
    def list(self) -> list[Task]: ...

# api.py
def get_task_store() -> TaskStore: ...   # returns the module-level singleton
router = APIRouter()
@router.post("/tasks", status_code=201, response_model=Task)
def create_task(body: TaskCreate, store: Annotated[TaskStore, Depends(get_task_store)]) -> Task: ...
@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskStore, Depends(get_task_store)]) -> list[Task]: ...
```

## Contract

No authentication (A8). JSON in, JSON out (`Content-Type: application/json`).

**`POST /tasks`**: create a task.

Request body (a JSON object; unknown fields are ignored):

| Field | Type | Rules |
|---|---|---|
| `title` | string, required | stripped of surrounding whitespace; 1–200 characters after stripping; non-strings rejected |
| `due_date` | string `YYYY-MM-DD` or `null`, optional (default `null`) | must be a real calendar date in exactly that form; past dates accepted |

- `201`, with body `{"id": "<uuid4 string>", "title": "<trimmed title>", "due_date": "YYYY-MM-DD" | null}` (AC-001.1, AC-001.2).
- `422`: invalid input. Nothing is stored (AC-001.5, AC-001.6). The body is FastAPI's native validation error:

```json
{"detail": [{"type": "string_too_short", "loc": ["body", "title"], "msg": "String should have at least 1 character", "input": ""}]}
```

  Each failing field adds one `detail` entry. `loc` is `["body", "title"]` or `["body", "due_date"]`, and that names the field. Tests assert on `loc`, not on `type` or `msg`. A body that is missing, not JSON or not an object gives `loc` `["body"]` or `["body", "title"]`, also 422.

**`GET /tasks`**: list every task.

- `200`, with body `[{"id": str, "title": str, "due_date": "YYYY-MM-DD" | null}, ...]`, in creation order, oldest first, with no limit. `[]` when no task exists since start (AC-001.3, AC-001.4, AC-001.7).

**Test hooks.** `from taskboard48_api.tasks import TaskStore, get_task_store`; `app.dependency_overrides[get_task_store] = lambda: store` with `store = TaskStore()`. To simulate a restart (AC-001.7), point the override at a new `TaskStore()`. Smoke tests reach the service only through `SMOKE_BASE_URL`. AC-001.1's create is `@pytest.mark.writes` and uses a `smoke-<uuid>` title. AC-001.3's `GET /tasks` (status 200, a JSON array) is the read-only check for staging and prod.

## Data

No persistence. Each `Task` is held as (`id`, `title`, `due_date`) in a process-local list and is lost on restart (AC-001.7).
