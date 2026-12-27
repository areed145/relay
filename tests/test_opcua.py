"""The OPC UA bridge against a simulated field: quality, late data, a link that drops and catches up, and never a write."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from asyncua import ua
from asyncua.server.address_space import AttributeService
from asyncua.server.internal_subscription import InternalSubscription
from conftest import KINDS, Server, eventually, free_port

from relay import Registry
from relay.app import Runtime
from relay.bridges import available, opcua
from relay.bridges.opcua import OpcUaBridge
from relay.config import BridgeConfig, Config

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drill" / "kit"))
import scada_sim  # noqa: E402

TAGS = {"GL-07.casing_p": "psi", "GL-07.tubing_p": "psi", "GLC.header_p": "psi"}
FIELD = f"nsu={scada_sim.URI};s=Field"


class Radio:
    """The link to the control system: ``cut`` ends it, and ``mute`` lets it hang, as a radio out of reach does."""

    def __init__(self, target: int) -> None:
        self.target, self.port, self.up, self.heard = target, free_port(), True, asyncio.Event()
        self.heard.set()
        self.ends: list[asyncio.StreamWriter] = []
        self.most = 100  # how many may use it at once

    async def start(self) -> Radio:
        self.server = await asyncio.start_server(self._join, "127.0.0.1", self.port)
        return self

    async def _join(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if not self.up or sum(not w.is_closing() for w in self.ends) >= 2 * self.most:
            writer.close()
            return
        try:
            far_reader, far_writer = await asyncio.open_connection("127.0.0.1", self.target)
        except OSError:
            writer.close()
            return
        self.ends += [writer, far_writer]
        await asyncio.gather(self._pipe(reader, far_writer), self._pipe(far_reader, writer))

    async def _pipe(self, a: asyncio.StreamReader, b: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            while data := await a.read(65536):
                await self.heard.wait()
                b.write(data)
                await b.drain()
        b.close()

    def cut(self) -> None:
        self.up = False
        for w in self.ends:
            w.transport.abort()
        self.ends.clear()

    def join(self) -> None:
        self.up = True

    async def stop(self) -> None:
        self.cut()
        self.heard.set()
        self.server.close()


@dataclass
class Site:
    """A field's Relay with the bridge, the radio and the control system at the other end."""

    nats: Server
    field: scada_sim.Field
    radio: Radio
    options: dict[str, Any] = field(default_factory=dict)
    rt: Runtime | None = None

    async def open(self, **options: Any) -> Site:
        self.options |= options
        spec = {"name": "field-scada", "type": "opcua", "service": "scada", "settle": 0.5,
                "url": f"opc.tcp://127.0.0.1:{self.radio.port}/field", "sample": 0.05, "nodes": [{"under": FIELD}],
                "entities": {"map": {"GL-07.casing_p": "ent_CASING"}}} | self.options
        cfg = Config.model_validate({
            "site": "northfield", "nats": {"servers": [self.nats.url]}, "store": "memory", "registry": {"paths": [str(KINDS)]},
            "topology": {"role": "standalone", "domains": {"scada": {}}},
            "state": {"routes": [{"match": "scada.*.tag.changed", "ref": "tag", "value": "value", "attributes": "attributes",
                                  "changed": "changed"}]},
            "bridges": [spec],
        })
        self.rt = Runtime(cfg)
        await self.rt.start(guard=False)
        return self

    async def shut(self) -> None:
        if self.rt:
            await self.rt.stop()
            self.rt = None

    @property
    def bridge(self) -> OpcUaBridge:
        assert self.rt
        b = self.rt.bridges["field-scada"]
        assert isinstance(b, OpcUaBridge)
        return b

    async def said(self, tag: str) -> list[dict[str, Any]]:
        assert self.rt
        rows = await self.rt.service.relay.replay("scada.>", limit=5000)
        return [r.model_dump(mode="json") for r in rows if r.data["tag"] == tag]

    async def values(self, tag: str) -> list[Any]:
        return [m["data"]["value"] for m in await self.said(tag)]

    async def has(self, tag: str, value: Any) -> None:
        async def check() -> bool:
            return value in await self.values(tag)

        await eventually(check, 20)

    async def now(self, tag: str) -> dict[str, Any]:
        """The tag's last value on Relay."""
        assert self.rt
        rows = await self.rt.service.relay.state(tag)
        return next(iter(rows[0]["components"].values())) if rows and rows[0]["components"] else {}

    async def shows(self, tag: str, **want: Any) -> dict[str, Any]:
        has: dict[str, Any] = {}

        async def check() -> bool:
            nonlocal has
            has = await self.now(tag)
            return bool(has) and all(has.get(k) == v for k, v in want.items())

        await eventually(check, 20)
        return has

    async def online(self, want: bool = True) -> None:
        async def check() -> bool:
            assert self.rt
            rows = await self.rt.service.relay.sources()
            return any(r["source"] == "scada" and (r["status"] == "online") is want for r in rows)

        await eventually(check, 20)


Make = Callable[..., Any]


@pytest.fixture
async def make(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Make]:
    monkeypatch.setattr(opcua, "PROBE_S", 0.2)
    monkeypatch.setattr(opcua, "ANSWER_S", 1.5)
    monkeypatch.setattr(opcua, "RETRY_S", 0.5)
    for name, short in (("HISTORY_S", 1.5), ("AGAIN_S", 0.2), ("LATER_S", 1.0), ("LOOK_S", 0.5)):
        monkeypatch.setattr(opcua, name, short, raising=False)
    monkeypatch.setattr(scada_sim.UaProcessor, "_process_message", scada_sim.UaProcessor._process_message)  # undone after
    sites: list[Site] = []

    async def go(tags: dict[str, str] | None = None, **field_options: Any) -> Site:
        scada = scada_sim.Field(free_port(), dict(tags or TAGS), **field_options)
        scada_sim.count(scada)
        await scada.start()
        port = int(scada.url.split(":")[2].split("/")[0])
        site = Site(nats_server, scada, await Radio(port).start())
        sites.append(site)
        return site

    yield go
    for site in sites:
        await site.shut()
        await site.radio.stop()
        await site.field.stop()
        assert not site.field.writes, f"the bridge asked the control system to change something: {site.field.writes}"


def ago(seconds: float) -> datetime:
    at = datetime.now(UTC) - timedelta(seconds=seconds)
    return at.replace(microsecond=at.microsecond // 1000 * 1000)


async def test_a_value_has_its_quality_unit_and_the_sources_time(make: Make) -> None:
    site = await make()
    at = await site.field.set("GL-07.casing_p", 1012.5, at=ago(40))
    await site.field.set("GL-07.tubing_p", 210.0, "UncertainLastUsableValue")
    await site.field.set("GLC.header_p", 1180.0, "BadNoCommunication")
    await site.open()
    await site.online()

    (first,) = await site.said("GL-07.casing_p")
    assert first["kind"] == "scada.tag.changed" and first["source"] == {"service": "scada", "site": "northfield"}
    assert datetime.fromisoformat(first["time"]) == at and first["entities"] == ["ent_CASING"]
    assert first["data"] == {
        "tag": "GL-07.casing_p", "value": 1012.5, "quality": "good", "component": "casing_p", "changed": at.isoformat(),
        "attributes": {"status": "Good", "unit_of_measurement": "psi"},
    }
    has = await site.shows("GL-07.tubing_p", value=210.0, quality="uncertain")
    assert has["attributes"]["status"] == "UncertainLastUsableValue"
    has = await site.shows("GLC.header_p", quality="bad")  # the number a bad value came with is nobody's to use
    assert has["value"] is None and has["attributes"]["status"] == "BadNoCommunication"

    await site.field.set("GL-07.casing_p", float("nan"))
    has = await site.shows("GL-07.casing_p", quality="bad")
    assert has["value"] is None and has["attributes"]["status"] == "Good: not a number"
    await site.field.set("GL-07.casing_p", 990.0)
    await site.shows("GL-07.casing_p", value=990.0, quality="good")
    assert site.bridge.describe() | {"status": "online", "tags": 3, "behind": 0, "missing": {}} == site.bridge.describe()


async def test_a_link_that_drops_catches_up_in_order_and_once(make: Make) -> None:
    site = await make(page=7)  # so what is missed takes several requests
    start = ago(3600)
    await site.field.set("GL-07.casing_p", 1000.0, at=start)
    await site.field.set("GLC.header_p", 1180.0, at=start)
    await site.open()
    await site.online()

    site.radio.cut()
    await site.online(False)
    await site.shows("GLC.header_p", quality="uncertain")
    missed = [(1001.0 + i, start + timedelta(seconds=60 * (i + 1))) for i in range(40)]
    for value, at in missed:
        await site.field.set("GL-07.casing_p", value, at=at)
    site.radio.join()
    await site.online()

    said = await site.said("GL-07.casing_p")
    assert [(m["data"]["value"], datetime.fromisoformat(m["time"])) for m in said] == [(1000.0, start), *missed]
    assert await site.values("GLC.header_p") == [1180.0]
    await site.shows("GL-07.casing_p", value=1040.0, quality="good")
    await site.field.set("GL-07.casing_p", 1100.0)
    await site.has("GL-07.casing_p", 1100.0)


async def test_a_radio_that_hangs_is_a_lost_link_too(make: Make) -> None:
    site = await make()
    await site.field.set("GL-07.casing_p", 1000.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.heard.clear()  # nothing is refused and nothing arrives
    await site.online(False)
    await site.field.set("GL-07.casing_p", 1001.0)
    await site.field.set("GL-07.casing_p", 1002.0)
    site.radio.cut()
    site.radio.heard.set()
    site.radio.join()
    await site.online()
    assert await site.values("GL-07.casing_p") == [1000.0, 1001.0, 1002.0]


async def test_late_data_goes_out_at_its_own_time_and_rolls_nothing_back(make: Make) -> None:
    site = await make()
    await site.field.set("GL-07.casing_p", 1000.0, at=ago(600))
    await site.open()
    await site.online()
    await site.field.set("GL-07.casing_p", 1000.0, "BadNoCommunication", ago(500))
    await site.shows("GL-07.casing_p", quality="bad")
    await site.field.set("GL-07.casing_p", 940.0, at=ago(5))  # the well's radio is back
    late = [(950.0 + i, ago(400 - 60 * i)) for i in range(4)]
    for value, at in late[:2]:
        await site.field.set("GL-07.casing_p", value, at=at, live=False)
    await site.has("GL-07.casing_p", 951.0)
    for value, at in late[2:]:  # and it is still sending what it had stored
        await site.field.set("GL-07.casing_p", value, at=at, live=False)
    await site.has("GL-07.casing_p", 953.0)

    said = {m["data"]["value"]: datetime.fromisoformat(m["time"]) for m in await site.said("GL-07.casing_p")}
    assert {v: said[v] for v, _ in late} == dict(late)
    assert len(await site.values("GL-07.casing_p")) == 7  # each once
    await site.shows("GL-07.casing_p", value=940.0, quality="good")


async def test_a_tag_that_is_good_again_shows_it_though_its_device_time_is_older(make: Make) -> None:
    site = await (await make()).open()
    tag, now = "GL-07.casing_p", datetime.now(UTC).replace(microsecond=0)
    await site.online()
    await site.field.set(tag, None, "BadNoCommunication", now)  # the server's clock says when it lost the device
    await site.shows(tag, quality="bad")
    await site.field.set(tag, 812.0, at=now - timedelta(seconds=40))  # and the device, when it measured what it now sends
    has = await site.shows(tag, quality="good", value=812.0)
    first = next(m for m in await site.said(tag) if m["data"]["value"] == 812.0)
    assert datetime.fromisoformat(has["changed"]) == datetime.fromisoformat(first["time"]) == now - timedelta(seconds=40)

    await site.field.set(tag, None, "BadNoCommunication", now - timedelta(seconds=30))
    await site.shows(tag, quality="bad")
    await site.field.set(tag, 815.0, at=now - timedelta(seconds=10))
    await site.field.set(tag, 814.0, at=now - timedelta(seconds=20), live=False)  # what the device had stored
    await site.has(tag, 814.0)
    await site.shows(tag, quality="good", value=815.0)


async def test_relay_restarts_and_goes_on_where_it_was(make: Make) -> None:
    site = await make()
    await site.field.set("GL-07.casing_p", 1000.0, at=ago(300))
    await site.field.set("GLC.header_p", 1180.0, at=ago(300))
    await site.open()
    await site.shows("GL-07.casing_p", value=1000.0)
    await site.shows("GLC.header_p", value=1180.0)
    await site.shut()
    for i in range(3):
        await site.field.set("GL-07.casing_p", 1001.0 + i, at=ago(200 - 10 * i))
    await site.field.set("GLC.header_p", 1180.0, "BadNoCommunication", ago(300))  # what it had is no longer good
    await site.open()
    await site.online()
    assert await site.values("GL-07.casing_p") == [1000.0, 1001.0, 1002.0, 1003.0]
    await site.shows("GLC.header_p", quality="bad")


async def test_nothing_is_lost_while_nats_is_away(make: Make, nats_server: Server) -> None:
    site = await make(kept=False)  # not even from a control system that keeps no history
    await site.field.set("GL-07.casing_p", 1000.0, at=ago(60))
    await site.open()
    await site.online()
    nats_server.stop()
    for i in range(5):
        await site.field.set("GL-07.casing_p", 1001.0 + i)
        await asyncio.sleep(0.15)
    nats_server.start()
    await site.has("GL-07.casing_p", 1005.0)
    values = await site.values("GL-07.casing_p")
    assert list(dict.fromkeys(values)) == [1000.0 + i for i in range(6)]  # one that NATS took as it died may come twice


async def test_a_tag_without_history_goes_on_from_its_present_value(make: Make) -> None:
    site = await make(kept=False)
    await site.field.set("GL-07.casing_p", 1000.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    await site.field.set("GL-07.casing_p", 1001.0)
    await site.field.set("GL-07.casing_p", 1002.0)
    site.radio.join()
    await site.online()
    assert await site.values("GL-07.casing_p") == [1000.0, 1002.0]


async def test_a_value_that_does_not_change_is_said_again(make: Make) -> None:
    site = await make()
    at = await site.field.set("GL-07.casing_p", 1000.0, at=ago(7000))
    await site.open(reread_every=1)
    await site.online()

    async def again() -> bool:
        return len(await site.values("GL-07.casing_p")) >= 3

    await eventually(again, 20)
    has = await site.now("GL-07.casing_p")
    assert has["value"] == 1000.0 and has["age_s"] < 5
    assert datetime.fromisoformat(has["changed"]) == at
    await site.shut()

    # said again a moment ago, and then a change arrives that happened a little before that
    await site.open(reread_every="1h")
    await site.shows("GL-07.casing_p", value=1000.0)
    await site.field.set("GL-07.casing_p", 900.0, at=ago(30))
    has = await site.shows("GL-07.casing_p", value=900.0)
    assert has["age_s"] < 25


async def test_a_wrong_clock_does_not_outrank_what_follows(make: Make, caplog: pytest.LogCaptureFixture) -> None:
    site = await make()
    ahead = await site.field.set("GL-07.casing_p", 1000.0, at=ago(-86400))
    await site.field.set("GL-07.tubing_p", 200.0, at=datetime(1970, 1, 1, 0, 0, 5, tzinfo=UTC))
    await site.open()
    await site.online()
    has = await site.shows("GL-07.casing_p", value=1000.0)
    assert has["age_s"] < 60 and has["attributes"]["source_time"] == ahead.isoformat()
    assert (await site.shows("GL-07.tubing_p", value=200.0))["age_s"] < 60
    await site.field.set("GL-07.casing_p", 1001.0)  # the clock was put right
    await site.shows("GL-07.casing_p", value=1001.0)
    assert "wrong clock" in caplog.text


async def test_a_server_that_is_suspended_is_offline(make: Make) -> None:
    site = await make()
    await site.open()
    await site.online()
    await site.field.state("Suspended")
    await site.online(False)
    assert site.rt
    (row,) = await site.rt.service.relay.sources()
    assert "Suspended" in row["reason"]
    await site.field.state("Running")
    await site.online()


async def test_tags_that_come_and_go(make: Make) -> None:
    site = await make()
    await site.field.set("GL-07.casing_p", 1000.0)
    gone = {"node": f"nsu={scada_sim.URI};s=GL-99.casing_p"}
    await site.open(rescan=0.5, nodes=[gone, {"under": FIELD, "match": ["*.casing_p", "*.flow"], "deadband": 5}])
    await site.shows("GL-99.casing_p", quality="bad")
    assert site.bridge.missing == {"GL-99.casing_p": "BadNodeIdUnknown"}
    assert set(site.bridge.tags) == {"GL-99.casing_p", "GL-07.casing_p"}  # nobody asked for the others
    await site.field.add("GL-25.flow", "bbl/d")
    await site.field.set("GL-25.flow", 80.0)
    await site.shows("GL-25.flow", value=80.0)
    await site.field.set("GL-25.flow", 82.0)  # within the deadband
    await site.field.set("GL-25.flow", 90.0)
    await site.has("GL-25.flow", 90.0)
    assert 82.0 not in await site.values("GL-25.flow")


CASING = "GL-07.casing_p"


def stored(site: Site, *rows: tuple[Any, datetime]) -> None:
    """Values that only the control system's history hears of."""
    for value, at in rows:
        dv = ua.DataValue(ua.Variant.from_python(value), ua.StatusCode(0), SourceTimestamp=at)
        site.field.history.keep(site.field.id(CASING), dv)


def history(site: Site, monkeypatch: pytest.MonkeyPatch, before: Callable[[int], Any]) -> None:
    """Have ``before`` run at each read of the casing pressure's history, with which one it is."""
    real, n = site.field.history.read_node_history, 0

    async def read(node: Any, *args: Any) -> Any:
        nonlocal n
        if node == site.field.id(CASING):
            n += 1
            await before(n)
        return await real(node, *args)

    monkeypatch.setattr(site.field.history, "read_node_history", read)


async def busy(_: int) -> None:
    raise ua.UaStatusCodeError(ua.StatusCodes.BadTooManyOperations)


async def bad_spell(site: Site, start: float = 30, end: float = 20) -> None:
    await site.field.set(CASING, None, "BadNoCommunication", ago(start))
    await site.shows(CASING, quality="bad")
    await site.field.set(CASING, 2.0, at=ago(end))
    await site.has(CASING, 2.0)


async def test_a_value_too_large_for_a_message_holds_up_no_other(make: Make) -> None:
    site = await make()
    name = ua.QualifiedName("report", site.field.space)
    big = ua.Variant.from_python("x" * 1_200_000)
    await site.field.folders["GL-07"].add_variable_with_id(site.field.id("GL-07.report"), name, big)
    await site.open()
    await site.online()
    await site.field.set(CASING, 2.0)
    await site.has(CASING, 2.0)
    has = await site.shows("GL-07.report", quality="bad", value=None)
    assert has["attributes"]["status"] == "Good: too large"


async def test_history_that_answers_slowly_is_read_later(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    await site.field.set(CASING, 2.0, at=ago(10))
    await site.field.set(CASING, 3.0, at=ago(5))
    history(site, monkeypatch, lambda n: asyncio.sleep(2 if n <= 3 else 0))  # longer than HISTORY_S
    site.radio.join()
    await site.online()
    await site.has(CASING, 2.0)
    assert sorted(await site.values(CASING)) == [1.0, 2.0, 3.0]
    await site.shows(CASING, value=3.0)


async def test_history_that_fails_for_a_moment_is_asked_again(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make(page=1)
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    for i in range(3):
        await site.field.set(CASING, 2.0 + i, at=ago(10 - i))
    failing = (1, 3)  # at the start, and then on a later page
    history(site, monkeypatch, lambda n: busy(n) if n in failing else asyncio.sleep(0))
    site.radio.join()
    await site.online()
    assert await site.values(CASING) == [1.0, 2.0, 3.0, 4.0]


async def test_late_data_waits_for_history_that_fails(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open(settle=0.2)
    await site.online()
    history(site, monkeypatch, lambda n: busy(n) if n <= 3 else asyncio.sleep(0))
    await bad_spell(site)
    stored(site, (5.0, ago(25)))
    await site.has(CASING, 5.0)


async def test_a_tag_removed_while_its_gap_waits_does_not_end_the_link(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open(rescan=0.5, settle=1)
    await site.online()
    await bad_spell(site)
    assert site.field.server
    await site.field.server.delete_nodes([site.field.nodes[CASING]])
    await site.shows(CASING, quality="bad")
    for _ in range(40):
        await asyncio.sleep(0.1)
        assert site.bridge.status == "online"


async def test_a_server_that_starts_before_its_tags_are_there(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    tags = dict(site.field.tags)
    for some in ({}, {"GLC.header_p": "psi"}):  # none of them, and then only some
        await site.field.stop()
        await site.online(False)
        site.field.tags.clear()
        site.field.tags.update(some)
        await site.field.start()
        if some:
            await site.online()
            await site.shows(CASING, quality="bad")
        else:
            await asyncio.sleep(1.5)
            assert site.bridge.status == "offline"  # it can't vouch for anything
    stored(site, (2.0, ago(3)), (3.0, ago(2)), (4.0, ago(1)))
    for tag, unit in tags.items():
        if tag not in site.field.nodes or tag != "GLC.header_p":
            await site.field.add(tag, unit)
    await site.shows(CASING, value=4.0, quality="good")  # long before the hourly look
    assert [v for v in dict.fromkeys(await site.values(CASING)) if v is not None] == [1.0, 2.0, 3.0, 4.0]


async def test_a_wrong_clock_does_not_stop_it_from_catching_up(make: Make) -> None:
    site = await (await make()).open()
    await site.online()
    await site.field.set(CASING, 1.0, at=ago(-86400))
    await site.has(CASING, 1.0)
    await site.field.set(CASING, 2.0)
    await site.has(CASING, 2.0)
    site.radio.cut()
    await site.online(False)
    for i in range(3):
        await site.field.set(CASING, 3.0 + i)
    site.radio.join()
    await site.online()
    said = await site.values(CASING)
    assert [v for v in said if v in (3.0, 4.0)] == [3.0, 4.0]


@pytest.mark.parametrize("reread_every", [None, "1h"])
@pytest.mark.parametrize("deadband", [0, 5])
async def test_the_last_value_comes_to_what_the_server_says(make: Make, reread_every: str | None, deadband: float) -> None:
    site = await make()
    await site.open(reread_every=reread_every, nodes=[{"under": FIELD, "deadband": deadband}])
    await site.online()
    now = datetime.now(UTC)
    await site.field.set(CASING, None, "BadNoCommunication", now)
    await site.shows(CASING, quality="bad")
    await site.field.set(CASING, 800.0, at=now - timedelta(seconds=40))
    await site.has(CASING, 800.0)
    await site.field.set(CASING, 801.0, at=now - timedelta(seconds=39))  # less than the deadband
    has = await site.shows(CASING, quality="good")
    assert has["value"] in (800.0, 801.0)  # which one depends on when it looked, and either is within the deadband
    if not deadband:
        await site.shows(CASING, quality="good", value=801.0)


async def test_a_steady_value_in_a_deadband_is_said_again(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1000.0, at=ago(60))
    await site.open(reread_every=1, nodes=[{"under": FIELD, "deadband": 5}])
    await site.online()
    await site.field.set(CASING, 1001.0, at=ago(30))
    assert (await site.shows(CASING, value=1001.0, quality="good"))["age_s"] < 40

    async def fresh() -> bool:
        return bool((await site.now(CASING))["age_s"] < 2)

    await eventually(fresh, 10)


async def test_a_quality_that_goes_back_while_the_link_is_down(make: Make) -> None:
    site, at = await make(), ago(60)
    await site.field.set(CASING, 1.0, at=at)
    await site.open()
    await site.online()
    await site.field.set(CASING, 1.0, "BadNoCommunication", at)
    await site.shows(CASING, quality="bad")
    site.radio.cut()
    await site.online(False)
    await site.field.set(CASING, 1.0, at=at)
    site.radio.join()
    await site.shows(CASING, quality="good", value=1.0)


async def test_many_late_values_go_out_once(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(900))
    await site.open(settle=0.3)
    await site.online()
    await bad_spell(site, 800, 400)
    stored(site, *((10.0 + i, ago(700 - i)) for i in range(150)))
    for i in range(130):  # more changes than it remembers, before the second read
        await site.field.set(CASING, 1000.0 + i)
        await asyncio.sleep(0.01)
    await site.has(CASING, 159.0)
    await asyncio.sleep(3.5)
    said = await site.values(CASING)
    live, late = [1000.0 + i for i in range(130)], [10.0 + i for i in range(150)]
    assert said.count(None) == 1
    assert sorted(v for v in said if v is not None) == [1.0, 2.0, *late, *live]


async def test_a_server_that_waits_with_its_first_values(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    real = InternalSubscription._subscription_loop

    async def loop(self: Any) -> None:  # one publishing interval, as the specification has it
        await asyncio.sleep(self.data.RevisedPublishingInterval / 1000)
        await real(self)

    monkeypatch.setattr(InternalSubscription, "_subscription_loop", loop)
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open(sample=0.4)
    await site.has(CASING, 1.0)
    for _ in range(2):
        site.radio.cut()
        await site.online(False)
        site.radio.join()
        await site.online()
        await asyncio.sleep(1)
    assert await site.values(CASING) == [1.0]


def clock_behind(monkeypatch: pytest.MonkeyPatch, by: timedelta) -> None:
    """Have the server's own clock be behind."""
    real = AttributeService.read

    def read(self: Any, *args: Any, **kw: Any) -> Any:
        out = []
        for dv in real(self, *args, **kw):
            value = dv.Value
            if value is not None and isinstance(value.Value, datetime):
                value = ua.Variant(value.Value - by, value.VariantType)
            out.append(replace(dv, Value=value, ServerTimestamp=datetime.now(UTC) - by))
        return out

    monkeypatch.setattr(AttributeService, "read", read)


async def test_a_server_whose_clock_is_hours_behind(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(6 * 3600 + 60))
    clock_behind(monkeypatch, timedelta(hours=6))
    await site.open()
    await site.online()
    await asyncio.sleep(4)
    assert len(await site.values(CASING)) <= 2  # as it came, and once to say that it still holds
    assert (await site.now(CASING))["age_s"] < 10


async def test_devices_ahead_of_a_server_whose_clock_is_behind(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    clock_behind(monkeypatch, timedelta(minutes=10))
    await site.field.set(CASING, 1.0, at=ago(1800))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    values = [10.0 + i for i in range(20)]
    for i, value in enumerate(values):
        await site.field.set(CASING, value, at=ago(1200 - 60 * i))
    site.radio.join()
    await site.online()
    assert [v for v in dict.fromkeys(await site.values(CASING)) if v in values] == values


async def test_a_steady_tag_that_goes_and_comes_back(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    tags = dict(site.field.tags)
    await site.field.stop()
    await site.online(False)
    site.field.tags = {"GLC.header_p": "psi"}
    await site.field.start()
    await site.shows(CASING, quality="bad")
    await site.field.add(CASING, tags[CASING])
    await site.shows(CASING, quality="good", value=1.0)


async def test_more_comes_during_a_read_than_can_wait(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(opcua, "HELD", 5)
    monkeypatch.setattr(opcua, "CLOCK_AHEAD", timedelta(0))
    monkeypatch.setattr(opcua, "HISTORY_S", 10)
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    reading, go_on, real = asyncio.Event(), asyncio.Event(), site.field.history.read_node_history

    async def read(node: Any, *args: Any) -> Any:
        rows = await real(node, *args)  # what it has now, sent after more has happened
        if node == site.field.id(CASING):
            reading.set()
            await go_on.wait()
        return rows

    monkeypatch.setattr(site.field.history, "read_node_history", read)
    site.radio.join()
    await reading.wait()
    values = [10.0 + i for i in range(20)]
    for value in values:
        await site.field.set(CASING, value)
        await asyncio.sleep(0.08)
    go_on.set()
    await site.online()
    assert [v for v in await site.values(CASING) if v in values] == values


async def test_history_that_is_always_slow_ends_no_link(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    await site.field.set(CASING, 2.0, at=ago(10))
    await site.field.set(CASING, 3.0, at=ago(5))
    await site.field.set("GLC.header_p", 9.0, at=ago(5))
    history(site, monkeypatch, lambda n: asyncio.sleep(3))
    site.radio.join()
    await site.online()
    await site.shows(CASING, value=3.0)
    assert 9.0 in await site.values("GLC.header_p")
    for _ in range(60):  # past the first tries at the stretch it couldn't read
        await asyncio.sleep(0.1)
        assert site.bridge.status == "online"
    assert [g.tries > 0 for g in site.bridge.gaps] == [True]


async def test_nats_goes_as_a_tag_goes_on_live(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    site.radio.cut()
    await site.online(False)
    await site.field.set(CASING, 2.0, at=ago(10))
    await site.field.set(CASING, 3.0, at=ago(9))
    monkeypatch.setattr(opcua, "AGAIN_S", 0.7)
    failing = True
    history(site, monkeypatch, lambda n: busy(n) if failing else asyncio.sleep(0))
    bridge, sent = site.bridge, 0
    send = bridge._send

    async def flaky(env: Any) -> bool:
        nonlocal sent
        sent += env.data["tag"] == CASING
        return False if env.data["tag"] == CASING and sent == 2 else await send(env)

    monkeypatch.setattr(bridge, "_send", flaky)
    site.radio.join()

    async def waits() -> bool:
        return CASING in bridge.tags and bool(bridge.tags[CASING].held)

    await eventually(waits, 10)
    live = [100.0 + i for i in range(150)]  # more than it remembers
    for value in live:
        await site.field.set(CASING, value)
        await asyncio.sleep(0.005)
    await site.online()
    failing = False
    await site.has(CASING, 2.0)
    await asyncio.sleep(1)
    assert sorted(await site.values(CASING)) == [1.0, 2.0, 3.0, *live]


@pytest.mark.parametrize("refuses", ["the link", "the server"])
async def test_only_one_connection_is_allowed(make: Make, monkeypatch: pytest.MonkeyPatch, refuses: str) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    if refuses == "the link":
        site.radio.most = 1
    else:
        monkeypatch.setattr(opcua, "HISTORY_S", 1.4)
        real = site.bridge._client

        async def refuse() -> None:
            raise ua.UaStatusCodeError(ua.StatusCodes.BadTooManySessions)

        async def client(answer: float) -> Any:
            made = await real(answer)
            if answer == opcua.HISTORY_S:
                made.connect = refuse
            return made

        monkeypatch.setattr(site.bridge, "_client", client)
    site.radio.cut()
    await site.online(False)
    for i in range(3):
        await site.field.set(CASING, 2.0 + i, at=ago(10 - i))
    site.radio.join()
    await site.online()
    assert await site.values(CASING) == [1.0, 2.0, 3.0, 4.0]


async def test_many_changes_while_nats_is_away(make: Make, nats_server: Server) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open()
    await site.online()
    nats_server.stop()
    values = [100.0 + i for i in range(300)]
    for value in values:
        await site.field.set(CASING, value)
        await asyncio.sleep(0.01)
    nats_server.start()
    await site.has(CASING, values[-1])
    await asyncio.sleep(1)
    said = await site.values(CASING)
    assert list(dict.fromkeys(said)) == [1.0, *values]
    assert len(said) <= 303  # one that NATS took as it died may come twice


async def test_a_tag_that_was_never_there_is_said_once(make: Make) -> None:
    site = await (await make()).open(nodes=[{"node": f"nsu={scada_sim.URI};s=GL-99.casing_p"}])
    await site.shows("GL-99.casing_p", quality="bad")
    await asyncio.sleep(4)
    assert len(await site.values("GL-99.casing_p")) == 1


async def test_a_second_bad_spell_has_its_own_reads(make: Make) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(60))
    await site.open(settle=0.4)
    await site.online()
    await bad_spell(site)
    await asyncio.sleep(3)
    await site.field.set(CASING, None, "BadNoCommunication", ago(15))
    await site.shows(CASING, quality="bad")
    await site.field.set(CASING, 3.0, at=ago(1))
    await site.has(CASING, 3.0)
    await asyncio.sleep(2.2)  # past the last read of the first spell, and the first of the second
    stored(site, (2.5, ago(10)))
    await site.has(CASING, 2.5)


async def test_a_tag_that_goes_while_nats_is_away(make: Make, nats_server: Server) -> None:
    site = await make()
    await site.field.set(CASING, 1.0, at=ago(5))
    await site.open(rescan=0.5)
    await site.online()
    await site.shows(CASING, value=1.0)
    nats_server.stop()
    assert site.field.server
    await site.field.server.delete_nodes([site.field.nodes[CASING]])
    await asyncio.sleep(2)
    nats_server.start()
    await site.shows(CASING, quality="bad")


async def test_it_signs_in_over_an_encrypted_link(make: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from asyncua.crypto.cert_gen import setup_self_signed_certificate
    from cryptography.x509.oid import ExtendedKeyUsageOID

    files = {}
    for who, use in (("relay", ExtendedKeyUsageOID.CLIENT_AUTH), ("scada", ExtendedKeyUsageOID.SERVER_AUTH),
                     ("other", ExtendedKeyUsageOID.SERVER_AUTH)):
        key, cert = files[who] = (tmp_path / f"{who}.key.pem", tmp_path / f"{who}.der")
        await setup_self_signed_certificate(key, cert, f"urn:{who}", "localhost", [use], {"commonName": who})
    site = await make(secure=files["scada"], user=("relay-read", "s3cret"))
    await site.field.set("GL-07.casing_p", 1000.0)
    monkeypatch.setenv("SCADA_PASSWORD", "s3cret")
    security = {"policy": "Basic256Sha256", "certificate": str(files["relay"][1]), "key": str(files["relay"][0]),
                "server_certificate": str(files["scada"][1])}
    signed = {"application_uri": "urn:relay", "user": "relay-read", "password_env": "SCADA_PASSWORD"}
    await site.open(security=security, **signed)
    await site.shows("GL-07.casing_p", value=1000.0)
    await site.shut()

    for wrong in ({"security": security | {"server_certificate": str(files["other"][1])}}, {"user": "someone"}):
        await site.open(**({"security": security} | signed | wrong))
        await asyncio.sleep(2)
        assert site.bridge.status == "offline"
        await site.shut()


async def test_it_warns_of_a_sign_in_that_can_write(make: Make, caplog: pytest.LogCaptureFixture) -> None:
    site = await make(writable=True)
    await site.open()
    await site.online()
    assert "this sign-in may write" in caplog.text


@pytest.mark.parametrize(("bad", "says"), [
    ({"url": "http://x"}, "opc.tcp"),
    ({"url": "opc.tcp://jo:secret@x:4840"}, "password_env"),
    ({"nodes": []}, "nodes"),
    ({"nodes": [{"node": "ns=2;s=a", "under": "ns=2;s=b"}]}, "either"),
    ({"nodes": [{"node": "ns=2;s=a", "write": True}]}, "unknown write"),
    ({"security": {"policy": "Basic256Sha256"}}, "certificate"),
    ({"settle": "soon"}, "duration"),
])
def test_a_mistake_in_the_config_is_refused(bad: dict[str, Any], says: str) -> None:
    options = {"name": "s", "type": "opcua", "url": "opc.tcp://x:4840", "nodes": [{"node": "ns=2;s=a"}]} | bad
    with pytest.raises(ValueError, match=says) as e:
        OpcUaBridge(None, BridgeConfig.model_validate(options))
    assert "secret" not in str(e.value)


def test_it_is_installed(registry: Registry) -> None:
    assert available()["opcua"] is OpcUaBridge
    assert registry.latest(opcua.KIND) == 1
