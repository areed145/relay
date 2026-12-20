"""Storage for the schema registry: SQLite for local runs, Postgres for a hub.

``open_store("sqlite:///var/lib/relay/relay.db")``, ``open_store("postgresql://relay@db/relay")``, or a bare path.
Only the registry is stored here. Messages live in JetStream.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS relay_kinds (
  kind        TEXT NOT NULL,
  version     INTEGER NOT NULL,
  schema      TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created     TEXT NOT NULL,
  PRIMARY KEY (kind, version)
)
"""


@dataclass(frozen=True, slots=True)
class KindRow:
    kind: str
    version: int
    schema: dict[str, Any]
    description: str
    created: str


class Store(Protocol):
    def put_kind(self, kind: str, version: int, schema: dict[str, Any], description: str) -> KindRow: ...
    def kinds(self) -> list[KindRow]: ...
    def close(self) -> None: ...


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _row(r: Sequence[Any]) -> KindRow:
    return KindRow(r[0], int(r[1]), json.loads(r[2]), r[3], r[4])


class SqliteStore:
    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(SCHEMA_SQL)
            self._db.commit()

    def put_kind(self, kind: str, version: int, schema: dict[str, Any], description: str) -> KindRow:
        row = KindRow(kind, version, schema, description, _now())
        with self._lock:
            self._db.execute(
                "INSERT INTO relay_kinds (kind, version, schema, description, created) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (kind, version) DO UPDATE SET schema = excluded.schema, "
                "description = excluded.description",
                (kind, version, json.dumps(schema, sort_keys=True), description, row.created),
            )
            self._db.commit()
        return row

    def kinds(self) -> list[KindRow]:
        with self._lock:
            rows = self._db.execute(
                "SELECT kind, version, schema, description, created FROM relay_kinds ORDER BY kind, version"
            ).fetchall()
        return [_row(r) for r in rows]

    def close(self) -> None:
        self._db.close()


class PostgresStore:
    def __init__(self, url: str) -> None:
        import psycopg

        self._conn = psycopg.connect(url, autocommit=True)
        self._lock = threading.Lock()
        with self._cursor() as cur:
            cur.execute(SCHEMA_SQL)

    @contextmanager
    def _cursor(self) -> Iterator[Any]:
        with self._lock, self._conn.cursor() as cur:
            yield cur

    def put_kind(self, kind: str, version: int, schema: dict[str, Any], description: str) -> KindRow:
        row = KindRow(kind, version, schema, description, _now())
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO relay_kinds (kind, version, schema, description, created) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (kind, version) DO UPDATE SET schema = excluded.schema, "
                "description = excluded.description",
                (kind, version, json.dumps(schema, sort_keys=True), description, row.created),
            )
        return row

    def kinds(self) -> list[KindRow]:
        with self._cursor() as cur:
            cur.execute("SELECT kind, version, schema, description, created FROM relay_kinds ORDER BY kind, version")
            return [_row(r) for r in cur.fetchall()]

    def close(self) -> None:
        self._conn.close()


class MemoryStore(SqliteStore):
    def __init__(self) -> None:
        super().__init__(":memory:")


def open_store(url: str | None) -> Store:
    if not url or url == "memory":
        return MemoryStore()
    if url.startswith(("postgres://", "postgresql://")):
        return PostgresStore(url)
    if url.startswith("sqlite:///"):
        return SqliteStore(url.removeprefix("sqlite:///") or ":memory:")
    return SqliteStore(url)
