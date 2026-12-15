# Project notes

## Task storage in Postgres (spec 002)

Tasks live in Postgres (`DATABASE_URL`). Several workers and replicas are
supported: they share the same table. The service creates its `tasks` table on
start (best-effort; also lazily before the first read or write), there is no
migration tool.
