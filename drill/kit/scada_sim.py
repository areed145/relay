"""A field's control system, simulated: an OPC UA server with tags that go bad, come late and are kept in a history.

    relay/.venv/bin/python relay/drill/kit/scada_sim.py --port 4840 --control 4841 --tags attributes.csv

``Field`` is the server, for tests in the same process. Run as a program, it takes its orders over HTTP on the control port:
``POST /set`` with ``[{tag, value, status, at, live}]``, ``POST /state`` with ``{state}``, and ``GET /asked``, which counts what
clients asked for, so a drill can show that nobody tried to write.

Each tag is a variable named as the historian names it (``GL-07.casing_p``) in the folder of its thing, with its unit. A value set
with ``live: false`` goes into the history alone, as when a radio sends what it had stored. A tag whose ``measurement`` in the CSV
is ``alarm`` is true or false: one of the control system's own alarms, on while it stands.
"""

from __future__ import annotations

import argparse
import bisect
import csv
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from asyncua import Server, ua
from asyncua.crypto.permission_rules import User, UserRole
from asyncua.server.history import HistoryStorageInterface
from asyncua.server.uaprocessor import UaProcessor

URI = "urn:field:northfield"
WRITES = ("Write", "HistoryUpdate", "Call", "AddNodes", "DeleteNodes", "AddReferences", "DeleteReferences")
SUFFIX = "Request_Encoding_DefaultBinary"
NAMES = {getattr(ua.ObjectIds, n): n.removesuffix(SUFFIX) for n in dir(ua.ObjectIds) if n.endswith(SUFFIX)}


class History(HistoryStorageInterface):
    """What the server kept, in the order it happened, whenever it arrived. It answers a page at a time."""

    def __init__(self, page: int) -> None:
        super().__init__(page)
        self.rows: dict[ua.NodeId, list[ua.DataValue]] = {}

    async def init(self) -> None: ...

    async def stop(self) -> None: ...

    def keep(self, node: ua.NodeId, dv: ua.DataValue) -> None:
        bisect.insort(self.rows.setdefault(node, []), dv, key=lambda d: d.SourceTimestamp)

    async def read_node_history(
        self, node_id: ua.NodeId, start: datetime | None, end: datetime | None, nb_values: int
    ) -> tuple[list[ua.DataValue], datetime | None]:
        assert start and end and start <= end, "the bridge asks forwards, with both ends"
        rows = [d for d in self.rows.get(node_id, []) if start <= d.SourceTimestamp <= end]
        page = min(self.max_history_data_response_size, nb_values or self.max_history_data_response_size)
        return rows[:page], rows[page].SourceTimestamp if len(rows) > page else None


class Field:
    def __init__(
        self,
        port: int,
        tags: dict[str, str],
        *,
        page: int = 200,
        kept: bool = True,
        writable: bool = False,
        secure: tuple[Path, Path] | None = None,
        user: tuple[str, str] | None = None,
        alarms: frozenset[str] = frozenset(),
        words: frozenset[str] = frozenset(),
    ) -> None:
        self.url = f"opc.tcp://127.0.0.1:{port}/field"
        self.secure, self.user = secure, user  # a key and a certificate; the one sign-in it takes
        self.tags, self.kept, self.writable = tags, kept, writable
        self.alarms = alarms  # tags that are true or false
        self.words = words  # tags whose value is a word, such as a mode
        self.history = History(page)
        self.asked: Counter[str] = Counter()
        self.nodes: dict[str, Any] = {}
        self.server: Server | None = None

    async def start(self) -> Field:
        """Start, or start again after ``stop`` with the same history and values."""
        self.server = server = Server(user_manager=self if self.user else None)
        await server.init()
        server.set_endpoint(self.url)
        if self.secure:
            await server.load_private_key(self.secure[0])
            await server.load_certificate(self.secure[1])
        policy = ua.SecurityPolicyType
        server.set_security_policy([policy.Basic256Sha256_SignAndEncrypt if self.secure else policy.NoSecurity])
        server.iserver.history_manager.set_storage(self.history)
        self.space = await server.register_namespace(URI)
        top = await server.nodes.objects.add_folder_with_id(self.id("Field"), ua.QualifiedName("Field", self.space))
        self.folders: dict[str, Any] = {"": top}
        for tag, unit in self.tags.items():
            await self.add(tag, unit)
        await server.start()
        return self

    def get_user(self, iserver: Any, username: str | None = None, password: str | None = None, certificate: Any = None) -> Any:
        """The server asks this of each sign-in."""
        return User(role=UserRole.User) if (username, password) == self.user else None

    def id(self, name: str) -> ua.NodeId:
        return ua.NodeId(name, self.space)

    async def add(self, tag: str, unit: str = "") -> None:
        assert self.server
        thing, _, name = tag.rpartition(".")
        if thing not in self.folders:
            self.folders[thing] = await self.folders[""].add_folder_with_id(self.id(thing), ua.QualifiedName(thing, self.space))
        rows = self.history.rows.get(self.id(tag))
        first = rows[-1] if rows else ua.DataValue(ua.Variant(), ua.StatusCode(ua.StatusCodes.BadWaitingForInitialData))
        called = ua.QualifiedName(name, self.space)
        zero = ua.Variant.from_python(False if tag in self.alarms else "" if tag in self.words else 0.0)
        var = await self.folders[thing].add_variable_with_id(self.id(tag), called, zero)
        await self.server.write_attribute_value(var.nodeid, first)
        if unit:
            info = ua.EUInformation(DisplayName=ua.LocalizedText(unit), Description=ua.LocalizedText(unit))
            await var.add_property(0, "EngineeringUnits", info)
        for attribute in (ua.AttributeIds.AccessLevel, ua.AttributeIds.UserAccessLevel):
            if self.kept:
                await var.set_attr_bit(attribute, ua.AccessLevel.HistoryRead)
            if self.writable:
                await var.set_attr_bit(attribute, ua.AccessLevel.CurrentWrite)
        self.tags[tag], self.nodes[tag] = unit, var

    async def set(self, tag: str, value: Any, status: str = "Good", at: datetime | None = None, *, live: bool = True) -> datetime:
        """Give a tag a value as of ``at``; with ``live=False`` only its history hears of it."""
        assert self.server
        at = at or datetime.now(UTC)
        is_now = ua.Variant() if value is None else ua.Variant.from_python(value)
        dv = ua.DataValue(is_now, ua.StatusCode(status), SourceTimestamp=at)
        self.history.keep(self.nodes[tag].nodeid, dv)
        if live:
            await self.server.write_attribute_value(self.nodes[tag].nodeid, dv)
        return at

    async def state(self, name: str) -> None:
        """What the server says of itself, such as ``Suspended``."""
        assert self.server
        value = ua.Variant(int(ua.ServerState[name]), ua.VariantType.Int32)
        await self.server.write_attribute_value(ua.NodeId(ua.ObjectIds.Server_ServerStatus_State), ua.DataValue(value))

    async def stop(self) -> None:
        if self.server:
            await self.server.stop()
            self.server = None

    @property
    def writes(self) -> dict[str, int]:
        """What clients asked for that would change something."""
        return {k: n for k, n in self.asked.items() if k in WRITES}


def count(field: Field) -> None:
    """Count each service that a client asks for, as it arrives."""
    handle = UaProcessor._process_message

    async def counted(self: Any, typeid: Any, *args: Any, **kw: Any) -> Any:
        field.asked[NAMES.get(typeid.Identifier, str(typeid.Identifier))] += 1
        return await handle(self, typeid, *args, **kw)

    UaProcessor._process_message = counted  # type: ignore[method-assign]


def app(field: Field) -> Any:
    from contextlib import asynccontextmanager

    from fastapi import FastAPI

    @asynccontextmanager
    async def life(_: Any) -> Any:
        await field.start()
        yield
        await field.stop()

    api = FastAPI(lifespan=life)

    @api.get("/healthz")
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @api.get("/asked")
    async def asked() -> dict[str, Any]:
        return {"asked": field.asked, "writes": field.writes}

    @api.post("/set")
    async def put(rows: list[dict[str, Any]]) -> dict[str, int]:
        for r in rows:
            at = datetime.fromisoformat(r["at"]) if r.get("at") else None
            await field.set(r["tag"], r.get("value"), r.get("status", "Good"), at, live=r.get("live", True))
        return {"set": len(rows)}

    @api.post("/state")
    async def state(body: dict[str, str]) -> dict[str, bool]:
        await field.state(body["state"])
        return {"ok": True}

    return api


def main() -> None:
    import uvicorn

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--port", type=int, default=4840)
    p.add_argument("--control", type=int, default=4841)
    p.add_argument("--tags", type=Path, required=True, help="a CSV with the columns tag, unit and measurement")
    a = p.parse_args()
    with a.tags.open(newline="") as f:
        rows = list(csv.DictReader(f))
    alarms = frozenset(r["tag"] for r in rows if r.get("measurement") == "alarm")
    field = Field(a.port, {r["tag"]: r.get("unit") or "" for r in rows}, alarms=alarms)
    count(field)
    uvicorn.run(app(field), host="127.0.0.1", port=a.control, log_level="warning")


if __name__ == "__main__":
    main()
