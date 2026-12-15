# Verification — 001 Create and list in-memory tasks

**Result:** pass
**Commit:** d03f9d2 · **Base:** d203295 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks_001.py::test_create_task_returns_201`, `tests/test_smoke_tasks_001.py::test_smoke_create_task` | `src/taskboard48_api/tasks/api.py:22`, `src/taskboard48_api/tasks/store.py:16` | asserts 201, non-empty string `id`, `title` "Buy milk", `due_date` "2027-01-31"; smoke is `smoke` + `writes` with a `smoke-<uuid>` title |
| AC-001.2 | met | `tests/test_tasks_001.py::test_create_without_due_date`, `::test_create_with_null_due_date` | `src/taskboard48_api/tasks/models.py:19`, `:24` | both forms (omitted, `null`) assert 201 and `due_date is None` |
| AC-001.3 | met | `tests/test_tasks_001.py::test_list_returns_created_tasks_in_order`, `tests/test_smoke_tasks_001.py::test_smoke_list_tasks` | `src/taskboard48_api/tasks/api.py:29`, `src/taskboard48_api/tasks/store.py:21` | exact list equality with the creation responses (order, fields, values) and 3 distinct ids; read-only smoke checks 200, array, unique ids |
| AC-001.4 | met | `tests/test_tasks_001.py::test_list_empty` | `src/taskboard48_api/tasks/store.py:12` | asserts 200 and `== []` on a fresh store |
| AC-001.5 | met | `tests/test_tasks_001.py::test_invalid_title_rejected` (8 cases), `::test_title_boundaries_and_trim` | `src/taskboard48_api/tasks/models.py:9-12` | missing, int, null, empty, whitespace-only, 201 chars, 201 chars after trimming: 422 with `loc == ["body","title"]` and list stays `[]`; 200 chars after trimming accepted and returned trimmed |
| AC-001.6 | met | `tests/test_tasks_001.py::test_invalid_due_date_rejected` (3 cases) | `src/taskboard48_api/tasks/models.py:21-31` | the three spec examples give 422 with `loc == ["body","due_date"]` and list stays `[]`; regex plus `date.fromisoformat` rejects datetimes and impossible dates |
| AC-001.7 | met | `tests/test_tasks_001.py::test_restart_empties_list` | `src/taskboard48_api/tasks/api.py:13`, `src/taskboard48_api/tasks/store.py:12` | restart simulated by a fresh `TaskStore` override as design.md decides; storage is process memory only, so a real restart empties it |

## Non-goals

No persistence, single-task read/update/delete, filtering, sorting options, pagination, authentication or time-of-day handling was added. No template-owned layout changed: `main.py` only gains the router import and `include_router`; health, ready, metrics and tracing are unchanged. ✔

## Deviations from the plan

- `tests/test_tasks_001.py` and `tests/test_smoke_tasks_001.py` are in no task's `files`: they are the acceptance tests written and frozen before the build (commits ca731d1, 59d9924); acceptable.
- `docs/specs/001-create-and-list-in-memory-tasks/{spec,design,plan}.md` changed outside task files: spec status `approved` to `building` plus changelog line, and the plan and design themselves; acceptable (process documents).
- Both tasks t1 and t2 are `done: true`. No `ux.md` (service). ✔

## Contract

Matches `design.md`: `POST /tasks` 201 with `response_model=Task`, `GET /tasks` 200 `list[Task]`, native FastAPI 422 with no custom handler, `get_task_store` dependency and the `TaskStore`/`get_task_store`/`router` re-exports from `tasks/__init__.py`; one `task_created` log event with `task_id`, no title logged. ✔

## Mutation check (report only)

11 of 15 mutants of the changed code were caught by the acceptance tests (73 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard48_api/tasks/api.py:19 return value → None`
- `src/taskboard48_api/tasks/models.py:26 or → and`
- `src/taskboard48_api/tasks/models.py:11 True → False`
- `src/taskboard48_api/tasks/models.py:11 1 → 2`
