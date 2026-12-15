# Project notes

## In-memory task storage (spec 001)

Tasks live in a process-local `TaskStore`. This is a deliberate limit: run the
service with a single worker and a single replica. With several workers or
replicas each process holds its own tasks, so `GET /tasks` returns different
results per request. Data is lost on restart (AC-001.7). Persistent storage
needs a later spec.
