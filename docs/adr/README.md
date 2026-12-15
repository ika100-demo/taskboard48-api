# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-task-storage.md) | Tasks are stored in Postgres through psycopg 3 and psycopg_pool with plain SQL; the service creates its schema itself, no migration tool |
