"""Native PostgreSQL connection pool helper for JuruIF Core Backend (`psycopg` v3)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


class PostgresDatabase:
    """Lazy-initialized thread-safe PostgreSQL connection pool using `psycopg_pool`."""

    def __init__(self, database_url: str, min_size: int = 1, max_size: int = 10) -> None:
        self.database_url = database_url.strip()
        self.min_size = min_size
        self.max_size = max_size
        self._pool: ConnectionPool[psycopg.Connection[dict[str, Any]]] | None = None

    def _get_pool(self) -> ConnectionPool[psycopg.Connection[dict[str, Any]]]:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not configured.")
        if self._pool is None:
            self._pool = ConnectionPool(
                conninfo=self.database_url,
                min_size=self.min_size,
                max_size=self.max_size,
                kwargs={"row_factory": dict_row},
                open=True,
            )
        return self._pool

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[dict[str, Any]]]:
        pool = self._get_pool()
        with pool.connection() as conn:
            yield conn

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None
