"""Storage for the schema registry and how people chose to be reached: SQLite for local runs, Postgres for a hub.

``open_store("sqlite:///var/lib/relay/relay.db")``, ``open_store("postgresql://relay@db/relay")``, or a bare path.
Messages aren't stored here: they live in JetStream.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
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

# A person's own ways to be reached; ``ways`` is null once they went back to the site's, so a version is never used twice.
REACH_SQL = """
CREATE TABLE IF NOT EXISTS relay_reach (
  person  TEXT PRIMARY KEY,
  version INTEGER NOT NULL,
  ways    TEXT,
  by_whom TEXT NOT NULL,
  at      TEXT NOT NULL
)
"""

# How each way last went for a person. A new address is a new row, so it starts out untested.
TRIES_SQL = """
CREATE TABLE IF NOT EXISTS relay_reach_tries (
  person    TEXT NOT NULL,
  channel   TEXT NOT NULL,
  address   TEXT NOT NULL,
  sent      TEXT,
  problem   TEXT,
  failed    TEXT,
  test      TEXT,
  tested    TEXT,
  confirmed TEXT,
  PRIMARY KEY (person, channel, address)
)
"""


# What a person changed about a watch on a piece (``body`` is null once it is as the config has it), and how each watch is.
PIECES_SQL = """
CREATE TABLE IF NOT EXISTS relay_piece_changes (
  id      TEXT PRIMARY KEY,
  version INTEGER NOT NULL,
  body    TEXT,
  by_whom TEXT NOT NULL,
  at      TEXT NOT NULL
)
"""
PIECE_STATES_SQL = """
CREATE TABLE IF NOT EXISTS relay_piece_states (
  id   TEXT PRIMARY KEY,
  body TEXT NOT NULL
)
"""
# A new site on its way in (joins.py). ``body`` has its code's secret for as long as that can be used.
JOINS_SQL = """
CREATE TABLE IF NOT EXISTS relay_joins (
  id   TEXT PRIMARY KEY,
  body TEXT NOT NULL
)
"""
TABLES = (SCHEMA_SQL, REACH_SQL, TRIES_SQL, PIECES_SQL, PIECE_STATES_SQL, JOINS_SQL)


@dataclass(frozen=True, slots=True)
class KindRow:
    kind: str
    version: int
    schema: dict[str, Any]
    description: str
    created: str


@dataclass(frozen=True, slots=True)
class ReachRow:
    """How one person chose to be reached. ``ways`` is None when they went back to the site's."""

    person: str
    version: int
    ways: list[dict[str, str]] | None
    by: str
    at: str


@dataclass(frozen=True, slots=True)
class TryRow:
    """How one way to reach a person last went."""

    channel: str
    address: str
    sent: str | None = None  # when its service last took a page
    problem: str | None = None  # why it last didn't, until it does again
    failed: str | None = None
    test: str | None = None  # the newest test page's id
    tested: str | None = None
    confirmed: str | None = None  # when the person last said a test arrived


@dataclass(frozen=True, slots=True)
class PieceRow:
    """What a person changed about a watch on a piece: ``on`` and ``after_s``, or None for as the config has it."""

    id: str
    version: int
    body: dict[str, Any] | None
    by: str
    at: str

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "version": self.version, "body": self.body, "by": self.by, "at": self.at}


TRIED = ("sent", "problem", "failed", "test", "tested", "confirmed")


class Store(Protocol):
    def put_kind(self, kind: str, version: int, schema: dict[str, Any], description: str) -> KindRow: ...
    def kinds(self) -> list[KindRow]: ...
    def reach(self, person: str) -> ReachRow | None: ...
    def reaches(self) -> list[ReachRow]: ...
    def put_reach(self, person: str, ways: list[dict[str, str]] | None, by: str, version: int) -> ReachRow | None: ...
    def tries(self, person: str) -> list[TryRow]: ...
    def note_try(self, person: str, channel: str, address: str, **what: str | None) -> None: ...
    def piece_changes(self) -> list[PieceRow]: ...
    def put_piece_change(self, key: str, body: dict[str, Any] | None, by: str, version: int) -> PieceRow | None: ...
    def set_piece_change(self, row: PieceRow) -> None: ...
    def piece_states(self) -> dict[str, dict[str, Any]]: ...
    def put_piece_state(self, key: str, body: dict[str, Any]) -> None: ...
    def joins(self) -> dict[str, dict[str, Any]]: ...
    def put_join(self, key: str, body: dict[str, Any]) -> None: ...
    def drop_join(self, key: str) -> None: ...
    def close(self) -> None: ...


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _reach_row(r: Sequence[Any]) -> ReachRow:
    try:
        ways = None if r[2] is None else json.loads(r[2])
    except ValueError:
        ways = None  # one spoiled row must not hide everyone else's
    return ReachRow(r[0], int(r[1]), ways if isinstance(ways, list) else None, r[3], r[4])


def _object(text: str | None) -> dict[str, Any] | None:
    try:
        found = json.loads(text) if text else None
    except ValueError:
        return None  # one spoiled row must not hide the others
    return found if isinstance(found, dict) else None


def _row(r: Sequence[Any]) -> KindRow:
    return KindRow(r[0], int(r[1]), json.loads(r[2]), r[3], r[4])


class _Reach(ABC):
    """The reach and piece tables, in SQL that SQLite and Postgres both take."""

    @abstractmethod
    def _all(self, sql: str, args: Sequence[Any] = ()) -> list[Sequence[Any]]:
        """Run one statement, commit it, and return its rows. ``?`` stands for a value."""

    def reach(self, person: str) -> ReachRow | None:
        rows = self._all("SELECT person, version, ways, by_whom, at FROM relay_reach WHERE person = ?", (person,))
        return _reach_row(rows[0]) if rows else None

    def reaches(self) -> list[ReachRow]:
        return [_reach_row(r) for r in self._all("SELECT person, version, ways, by_whom, at FROM relay_reach ORDER BY person")]

    def put_reach(self, person: str, ways: list[dict[str, str]] | None, by: str, version: int) -> ReachRow | None:
        """Keep ``ways`` as the version after ``version`` (0 for the first), or None when that isn't the newest any more."""
        row = (version + 1, None if ways is None else json.dumps(ways), by, _now())
        if version:
            sql = "UPDATE relay_reach SET version = ?, ways = ?, by_whom = ?, at = ? WHERE person = ? AND version = ?"
            done = self._all(sql + " RETURNING person, version, ways, by_whom, at", (*row, person, version))
        else:
            sql = "INSERT INTO relay_reach (version, ways, by_whom, at, person) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING"
            done = self._all(sql + " RETURNING person, version, ways, by_whom, at", (*row, person))
        return _reach_row(done[0]) if done else None

    def tries(self, person: str) -> list[TryRow]:
        found = self._all(f"SELECT channel, address, {', '.join(TRIED)} FROM relay_reach_tries WHERE person = ?", (person,))
        return [TryRow(*r) for r in found]

    def note_try(self, person: str, channel: str, address: str, **what: str | None) -> None:
        """Set some of :data:`TRIED` for one way, and leave the rest as they are."""
        if unknown := set(what) - set(TRIED):
            raise ValueError(f"not something kept about a way: {sorted(unknown)}")
        names = list(what)
        self._all(
            f"INSERT INTO relay_reach_tries (person, channel, address, {', '.join(names)}) "
            f"VALUES (?, ?, ?, {', '.join('?' * len(names))}) ON CONFLICT (person, channel, address) "
            f"DO UPDATE SET {', '.join(f'{n} = excluded.{n}' for n in names)}",
            (person, channel, address, *what.values()),
        )

    # -- the watches on pieces ----------------------------------------------------------------------------------
    def piece_changes(self) -> list[PieceRow]:
        rows = self._all("SELECT id, version, body, by_whom, at FROM relay_piece_changes ORDER BY id")
        return [PieceRow(r[0], int(r[1]), _object(r[2]), r[3], r[4]) for r in rows]

    def put_piece_change(self, key: str, body: dict[str, Any] | None, by: str, version: int) -> PieceRow | None:
        """Keep ``body`` as the version after ``version``, or None when that isn't the newest any more."""
        row = PieceRow(key, version + 1, body, by, _now())
        done = self._all(
            "INSERT INTO relay_piece_changes (id, version, body, by_whom, at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET version = excluded.version, body = excluded.body, by_whom = excluded.by_whom, "
            "at = excluded.at WHERE relay_piece_changes.version = ? RETURNING id",
            (key, row.version, None if body is None else json.dumps(body), by, row.at, version),
        )
        return row if done else None

    def set_piece_change(self, row: PieceRow) -> None:
        """Take over a change that was made at the hub, unless a newer one is here."""
        self._all(
            "INSERT INTO relay_piece_changes (id, version, body, by_whom, at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET version = excluded.version, body = excluded.body, by_whom = excluded.by_whom, "
            "at = excluded.at WHERE relay_piece_changes.version < excluded.version",
            (row.id, row.version, None if row.body is None else json.dumps(row.body), row.by, row.at),
        )

    def piece_states(self) -> dict[str, dict[str, Any]]:
        rows = self._all("SELECT id, body FROM relay_piece_states ORDER BY id")
        return {r[0]: body for r in rows if (body := _object(r[1]))}

    def put_piece_state(self, key: str, body: dict[str, Any]) -> None:
        self._all(
            "INSERT INTO relay_piece_states (id, body) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET body = excluded.body",
            (key, json.dumps(body)),
        )

    # -- new sites ----------------------------------------------------------------------------------------------
    def joins(self) -> dict[str, dict[str, Any]]:
        rows = self._all("SELECT id, body FROM relay_joins ORDER BY id")
        return {r[0]: body for r in rows if (body := _object(r[1]))}

    def put_join(self, key: str, body: dict[str, Any]) -> None:
        self._all(
            "INSERT INTO relay_joins (id, body) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET body = excluded.body",
            (key, json.dumps(body)),
        )

    def drop_join(self, key: str) -> None:
        self._all("DELETE FROM relay_joins WHERE id = ?", (key,))


class SqliteStore(_Reach):
    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            for sql in TABLES:
                self._db.execute(sql)
            self._db.commit()

    def _all(self, sql: str, args: Sequence[Any] = ()) -> list[Sequence[Any]]:
        with self._lock, self._db:
            return self._db.execute(sql, tuple(args)).fetchall()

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


class PostgresStore(_Reach):
    def __init__(self, url: str) -> None:
        import psycopg

        # a server that is gone is noticed in seconds, and one that is back is connected to again
        self._connect = partial(psycopg.connect, url, autocommit=True, connect_timeout=5, tcp_user_timeout=10_000)
        self._lost = psycopg.OperationalError
        self._conn = self._connect()
        self._lock = threading.Lock()
        with self._cursor() as cur:
            for sql in TABLES:
                cur.execute(sql)

    def _all(self, sql: str, args: Sequence[Any] = ()) -> list[Sequence[Any]]:
        try:
            return self._run(sql, args)
        except self._lost:
            if not self._conn.closed:
                raise
            return self._run(sql, args)  # it went away since the last statement

    def _run(self, sql: str, args: Sequence[Any]) -> list[Sequence[Any]]:
        with self._cursor() as cur:
            cur.execute(sql.replace("?", "%s"), tuple(args))
            return cur.fetchall() if cur.description else []

    @contextmanager
    def _cursor(self) -> Iterator[Any]:
        with self._lock:
            if self._conn.closed:
                self._conn = self._connect()
            with self._conn.cursor() as cur:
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
