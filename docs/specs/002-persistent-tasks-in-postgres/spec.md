---
spec_id: 002-persistent-tasks-in-postgres
title: Persistent tasks in Postgres
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard48-gitops:001-persistent-tasks-in-postgres-with-web-ui
---

# 002 — Persistent tasks in Postgres

## Problem

The Task API of taskboard48 keeps tasks in memory: every restart or redeploy loses all tasks, and the API can run as a single replica only, because each process would hold its own list. People also have no way to use the system without calling the API by hand, since the web site has no features yet. This feature keeps tasks in a Postgres database, so that they survive restarts and are shared by every API instance, and lets people see and create tasks in the web UI.

## System context

Slice of the system plan `001-persistent-tasks-in-postgres-with-web-ui` in `ika100-demo/taskboard48-gitops` for `taskboard48-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given tasks were created with `POST /tasks`, when the Task API restarts or is redeployed, then `GET /tasks` still returns every one of them with the same `id`, `title` and `due_date`, oldest first.
- **AC-001.2** Given the Task API runs as 2 instances, when a task is created through one instance, then a `GET /tasks` answered by either instance contains that task.
- **AC-001.3** Given the database cannot be reached, when a caller sends `POST /tasks` or `GET /tasks`, then the response is 503 with a JSON `detail` message, the readiness probe `/ready` answers 503, and once the database is reachable again no task from the failed requests appears in `GET /tasks`.
- **AC-001.4** Given the Task API is running, when a caller sends `POST /tasks` and `GET /tasks`, then the request and response format, status codes (201, 200) and the 422 validation of `title` (1 to 200 characters after trimming) and `due_date` (`YYYY-MM-DD`) are unchanged from the in-memory version. (guard)

### Contract

Provider: `taskboard48-api`, reached in-cluster at `http://taskboard48-api` (`TASK_API_URL` of the web). Consumer:
`taskboard48-web` (server side only). JSON, UTF-8, no authentication.

**Task object**

| field | type | notes |
|---|---|---|
| `id` | string | non-empty, opaque, server-generated, unique, stable across restarts |
| `title` | string | trimmed, 1 to 200 characters |
| `due_date` | string or null | calendar date `YYYY-MM-DD`, or `null` |

**`GET /tasks`** — 200 with a JSON array of every task object, oldest first (creation order); `[]` when there is none.
503 `{"detail": "<string>"}` when the database cannot be reached.

**`POST /tasks`** — request `{"title": string, "due_date": string | null}`; `due_date` may be omitted (same as null);
unknown extra fields are ignored. 201 with the created task object. 422 on invalid input (see Errors). 503
`{"detail": "<string>"}` when the database cannot be reached; the task is then not stored.

**`GET /ready`** — 200 when the database answers a check query, else 503. **`GET /health`** — 200 while the process runs,
independent of the database.

No events.

### Rules

```yaml
rules:
  - id: title-required
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    code: missing
    provider: taskboard48-api
    consumers: [taskboard48-web]
  - id: title-min
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    code: string_too_short
    provider: taskboard48-api
    consumers: [taskboard48-web]
  - id: title-max
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    code: string_too_long
    provider: taskboard48-api
    consumers: [taskboard48-web]
```

Prose rules: the title length is counted after trimming surrounding whitespace, so a whitespace-only title fails `title-min`.
`title` must be a JSON string (else 422, `type` string_type). `due_date` is optional; when present and not null it must be a
real calendar date in exactly `YYYY-MM-DD` form (else 422 with `loc` ending in `due_date`, `type` value_error); past dates are
accepted. The web UI checks the title rules before sending; it sends the date from a date input, so it does not check the date.

### Errors

`service-python` provider:

```yaml
errors:
  status: 422
  body: {list: detail, field: loc, rule: type, message: msg}
  unlisted: {message: "Task could not be saved, please try again"}
  shown: {taskboard48-web: provider}
```

A 422 body is FastAPI's native form: `{"detail": [{"loc": ["body", "title"], "type": "string_too_long", "msg": "..."}]}`.
The web maps an entry by the last part of `loc` and shows its `msg` next to that field, keeping the input.

503 (database down) has `{"detail": "<string>"}`. The web treats a 503, any other status the contract does not list for the
call, a body that is not the stated JSON, a timeout or an unreachable API alike: listing shows "Tasks could not be loaded",
creating shows "Task could not be saved, please try again" and keeps the input. It never retries a `POST /tasks` by itself.

### Timeouts

- Web to Task API, `GET /tasks` and `POST /tasks`: 5 seconds per request (connect and response together), no automatic retry.
  On timeout or connection error the web behaves as for an unlisted response (above); the page itself still renders.
- Task API to Postgres: connect timeout 3 seconds, statement timeout 3 seconds; when either is hit, or no connection can be
  obtained, the request answers 503 within 5 seconds and a write is rolled back (no partial task).
- `GET /ready`: its database check uses a 1 second timeout and answers 503 on failure, so Kubernetes takes the instance out of
  rotation until the database is back (A7).
- A slow or down database therefore never makes the web wait longer than its own 5 seconds.

### Contract rules

Copy: `contract/001-persistent-tasks-in-postgres-with-web-ui.json`, from plan `001-persistent-tasks-in-postgres-with-web-ui` at `ika100-demo/taskboard48-gitops@95d5578`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Code | Role |
|---|---|---|---|---|---|---|---|
| title-max | POST /tasks | title | max_length | 200 | 422 | string_too_long | provider |
| title-min | POST /tasks | title | min_length | 1 | 422 | string_too_short | provider |
| title-required | POST /tasks | title | required | True | 422 | missing | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; the message shown: the provider's message at the field; responses the contract does not list: show "Task could not be saved, please try again".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
- replicas `2` in `dev`

### Notes for this repo

Connect with `DATABASE_URL` (set by the platform; tests use a throwaway Postgres). The service creates its own table on
start if missing. `id` stays an opaque server-generated string; order by creation (a timestamp plus a sequence, so equal
timestamps keep their order). The single-replica / single-worker note in docs/project-notes.md ends with this spec.
Timeouts per `## Timeouts` of the plan.

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks were created with `POST /tasks` and the service is started again (new process, same database from `DATABASE_URL`), when a caller sends `GET /tasks`, then the response is 200 with every one of them, each with the same `id`, `title` and `due_date`, oldest first (system AC-001.1) (replaces AC-001.7)
- **AC-002.2** Given the database holds no task, when a caller sends `GET /tasks`, then the response is 200 with `[]` (system AC-001.1) (replaces AC-001.4)
- **AC-002.3** Given two instances of the service run against the same database, when a task is created with `POST /tasks` through one of them, then `GET /tasks` answered by either instance contains that task (system AC-001.2)
- **AC-002.4** Given the database cannot be reached, when a caller sends `POST /tasks` or `GET /tasks`, then the response is 503 within 5 seconds with a JSON body `{"detail": "<non-empty string>"}`, `GET /ready` answers 503, and `GET /health` still answers 200 (system AC-001.3)
- **AC-002.5** Given `POST /tasks` answered 503 because the database could not be reached, when the database is reachable again, then `GET /ready` answers 200 and `GET /tasks` contains no task from the failed request (system AC-001.3)
- **AC-002.6** Given the database is reachable, when a caller sends `POST /tasks` and `GET /tasks`, then the bodies, the status codes 201 and 200, and the 422 answers for `title` (missing, not a string, empty or longer than 200 characters after trimming; `type` missing, string_type, string_too_short, string_too_long) and for `due_date` (not a `YYYY-MM-DD` calendar date) are those of spec 001 AC-001.1 to AC-001.6, and a rejected request stores no task (system AC-001.4)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-15 created from the system plan, with its criteria (spec 147)
- 2026-12-15 approved
- 2026-12-15 building
- 2026-12-15 done
