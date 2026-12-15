---
spec_id: 001-create-and-list-in-memory-tasks
title: Create and list in-memory tasks
status: done
priority: P1
shape: service-python
---

# 001 — Create and list in-memory tasks

## Problem

The Task API has no task features yet: callers of the taskboard48 system cannot record a task or see the tasks recorded so far. This first feature lets a caller create tasks with a title and an optional due date and list them, so that the system's clients have something to build on. Tasks are kept in memory only; durable storage is a later step.

## Stories

As a client of the Task API, I want to create a task with a title and, if I know it, a due date, so that the task is recorded.

As a client of the Task API, I want to list all recorded tasks, so that I can show what is still to do.

## Acceptance criteria

- **AC-001.1** Given the service is running, when a caller sends `POST /tasks` with JSON `{"title": "Buy milk", "due_date": "2027-01-31"}`, then the response is 201 with JSON containing a non-empty string `id`, `"title": "Buy milk"` and `"due_date": "2027-01-31"`. (smoke)
- **AC-001.2** Given the service is running, when a caller sends `POST /tasks` with only `{"title": "Call Bob"}` (or with `"due_date": null`), then the response is 201 and the returned task has `"due_date": null`.
- **AC-001.3** Given tasks were created, when a caller sends `GET /tasks`, then the response is 200 with a JSON array holding every created task, each with `id`, `title` and `due_date` exactly as returned on creation, in the order they were created (oldest first), and no two tasks share an `id`. (smoke)
- ~~**AC-001.4**~~ superseded by AC-002.2 on 2026-12-15: Given no task has been created since the service started, when a caller sends `GET /tasks`, then the response is 200 with an empty JSON array `[]`.
- **AC-001.5** Given the service is running, when a caller sends `POST /tasks` with the `title` missing, not a string, empty or only whitespace after trimming, or longer than 200 characters after trimming, then the response is 422 naming the `title` field, and a following `GET /tasks` does not contain a new task.
- **AC-001.6** Given the service is running, when a caller sends `POST /tasks` with a `due_date` that is not a calendar date in `YYYY-MM-DD` form (for example `"31.01.2027"`, `"2027-02-30"` or `"2027-01-31T10:00:00"`), then the response is 422 naming the `due_date` field, and a following `GET /tasks` does not contain a new task.
- ~~**AC-001.7**~~ superseded by AC-002.1 on 2026-12-15: Given tasks were created, when the service restarts, then `GET /tasks` returns `[]`.

## Non-goals

- Durable storage: tasks survive no restart and are not shared between running instances.
- Reading, updating, completing or deleting a single task.
- Filtering, sorting options, search or pagination of the list.
- Users, ownership or authentication: anyone who can reach the service may create and list tasks.
- Due times or time zones; a due date is a calendar date only.

## Assumptions

- **A1** The endpoints are `POST /tasks` (create) and `GET /tasks` (list), with JSON fields `id`, `title`, `due_date` (other option: other paths or camelCase `dueDate`; affects AC-001.1, AC-001.2, AC-001.3).
- **A2** A successful create answers 201 with the created task; invalid input answers 422 in the framework's standard validation-error form naming the field (other option: 400 with a custom error body; affects AC-001.1, AC-001.5, AC-001.6).
- **A3** `id` is a server-generated opaque string, unique within the running service (other option: sequential integers; affects AC-001.1, AC-001.3).
- **A4** The title is trimmed of surrounding whitespace, must be 1 to 200 characters after trimming, and is returned trimmed (other option: no trimming, other length limit; affects AC-001.1, AC-001.5).
- **A5** The due date is an ISO calendar date `YYYY-MM-DD`; dates in the past are accepted (other option: date-time values, or rejecting past dates; affects AC-001.1, AC-001.6).
- **A6** The list returns all tasks in creation order, oldest first, with no limit (other option: newest first, or a page limit; affects AC-001.3).
- **A7** Unknown extra fields in the create body are ignored (other option: reject with 422; affects AC-001.1).
- **A8** Creating and listing tasks needs no authentication: anyone who can reach the service may do both (other option: a shared API key; affects AC-001.1, AC-001.3) (answered by the user 2026-12-15).

## Notes for the architect

- In-memory storage is per process: with more than one replica or worker, callers would see different lists. The component should run as a single replica and single worker while this spec holds.
- The smoke test for AC-001.1 creates data, so it runs only in dev; AC-001.3's list read can serve as the read-only smoke check in staging and prod.

## Open questions

- ~~May anyone who can reach the service create and list tasks without authentication? (suggested: yes, no authentication in this spec; alternatives: require a shared API key, or limit the feature to dev until authentication exists; affects AC-001.1, AC-001.3, new criterion)~~ Answered 2026-12-15: yes, no authentication in this spec; folded into A8 and Non-goals.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-15 created
- 2026-12-15 priority P1 proposed: P1: normal bug or feature
- 2026-12-15 amended: authentication question answered (no authentication), recorded as A8 and in Non-goals
- 2026-12-15 approved
- 2026-12-15 building
- 2026-12-15 done
- 2026-12-15 AC-001.7 superseded by AC-002.1
- 2026-12-15 AC-001.4 superseded by AC-002.2
