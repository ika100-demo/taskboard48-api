"""Postgres-backed task store (spec 002): psycopg 3, a lazy sync pool, plain SQL."""

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import psycopg
import psycopg.errors
import structlog
from psycopg_pool import ConnectionPool, PoolClosed, PoolTimeout

from taskboard48_api.tasks.models import Task
from taskboard48_api.tasks.store import StoreUnavailable

logger = structlog.get_logger(__name__)

CONNECT_TIMEOUT_S = 3
STATEMENT_TIMEOUT_MS = 3000
POOL_TIMEOUT_S = 3.0
READY_TIMEOUT_S = 1.0

_SCHEMA_LOCK_KEY = 4_815_162_342

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id text NOT NULL UNIQUE,
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date date NULL,
    created_at timestamptz NOT NULL DEFAULT now()
)
"""

_UNAVAILABLE_ERRORS = (
    psycopg.OperationalError,
    psycopg.InterfaceError,
    psycopg.errors.QueryCanceled,
    PoolTimeout,
    PoolClosed,
)


class PostgresTaskStore:
    def __init__(self, dsn: str | None) -> None:
        self._dsn = dsn
        self._pool: ConnectionPool | None = None
        self._pool_lock = threading.Lock()
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        self._missing_logged = False

    def _get_pool(self) -> ConnectionPool:
        if self._dsn is None:
            if not self._missing_logged:
                self._missing_logged = True
                logger.error("database_url_missing")
            raise StoreUnavailable("DATABASE_URL is not set")
        with self._pool_lock:
            if self._pool is None:
                pool = ConnectionPool(
                    self._dsn,
                    min_size=1,
                    max_size=5,
                    timeout=POOL_TIMEOUT_S,
                    open=False,
                    check=ConnectionPool.check_connection,
                    kwargs={
                        "connect_timeout": CONNECT_TIMEOUT_S,
                        "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
                    },
                )
                pool.open(wait=False)
                self._pool = pool
            return self._pool

    @contextmanager
    def _mapped(self) -> Iterator[None]:
        try:
            yield
        except _UNAVAILABLE_ERRORS as exc:
            logger.warning("task_store_unavailable", error=type(exc).__name__)
            raise StoreUnavailable(type(exc).__name__) from exc

    def ensure_schema(self) -> None:
        pool = self._get_pool()
        with self._mapped(), pool.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_KEY,))
            conn.execute(_CREATE_TABLE)

    def _ensure_schema_once(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if not self._schema_ready:
                self.ensure_schema()
                self._schema_ready = True

    def add(self, title: str, due_date: date | None) -> Task:
        self._ensure_schema_once()
        pool = self._get_pool()
        task_id = str(uuid.uuid4())
        with self._mapped(), pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO tasks (id, title, due_date) VALUES (%s, %s, %s)"
                " RETURNING id, title, due_date",
                (task_id, title, due_date),
            ).fetchone()
        if row is None:  # pragma: no cover - INSERT ... RETURNING always yields a row
            raise StoreUnavailable("insert returned no row")
        return Task(id=row[0], title=row[1], due_date=row[2])

    def list(self) -> list[Task]:
        self._ensure_schema_once()
        pool = self._get_pool()
        with self._mapped(), pool.connection() as conn:
            rows = conn.execute(
                "SELECT id, title, due_date FROM tasks ORDER BY created_at, seq"
            ).fetchall()
        return [Task(id=r[0], title=r[1], due_date=r[2]) for r in rows]

    def ping(self) -> None:
        pool = self._get_pool()
        with self._mapped(), pool.connection(timeout=READY_TIMEOUT_S) as conn:
            conn.execute("SET LOCAL statement_timeout = '1s'")
            conn.execute("SELECT 1")

    def close(self) -> None:
        with self._pool_lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.close()
