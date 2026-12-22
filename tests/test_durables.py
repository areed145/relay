"""A durable consumer whose pattern changes (#178, areed145/dispatch#22): nothing lost, repeated, stale or reordered."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest
from conftest import Server, eventually, standalone_config

from relay import Envelope, Registry, Relay
from relay.bridges.influxdb import InfluxDbBridge
from relay.bridges.notify import NotifyBridge
from relay.config import BridgeConfig, Config, StateRoute
from relay.durables import follow
from relay.service import RelayService
from relay.topology import apply

ALERTS, DOORS, ALL = "demo.*.alert.*", "demo.*.door.*", "demo.*.*.*"


@pytest.fixture
async def relay(nats_server: Server) -> AsyncIterator[Relay]:
    cfg = standalone_config(nats_server.url)
    async with Relay("demo", "lake", servers=[nats_server.url]) as r:
        await apply(r.js, cfg)
        yield r


async def say(relay: Relay, *names: str) -> None:
    """Publish ``alert.opened`` as ``demo.alert.opened`` and so on, and wait for the stream consumers read to have it."""
    stream = await relay.stream_for("demo.>")
    before = (await relay.js.stream_info(stream)).state.last_seq
    for n in names:
        await relay.publish(f"demo.{n}", {"to": ["adam"], "title": n})

    async def there() -> bool:
        return bool((await relay.js.stream_info(stream)).state.last_seq >= before + len(names))

    await eventually(there)


@contextlib.asynccontextmanager
async def reading(relay: Relay, pattern: str, handler: Callable[[Envelope], Awaitable[None]], **kw: Any) -> AsyncIterator[None]:
    task = await relay.consume(pattern, "d", handler, **kw)
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def into(got: list[str]) -> Callable[[Envelope], Awaitable[None]]:
    async def handle(env: Envelope) -> None:
        got.append(env.kind.removeprefix("demo."))

    return handle


async def test_a_changed_pattern_keeps_its_place_and_leaves_history(relay: Relay) -> None:
    got: list[str] = []
    async with reading(relay, ALERTS, into(got)):
        await say(relay, "alert.a")
        await eventually(lambda: got == ["alert.a"])
    await say(relay, "door.old", "alert.missed", "door.old")
    async with reading(relay, ALL, into(got)):
        await say(relay, "door.new", "alert.b", "door.new")
        await eventually(lambda: len(got) >= 5)
    assert got == ["alert.a", "alert.missed", "door.new", "alert.b", "door.new"]
    await say(relay, "door.missed")
    async with reading(relay, ALL, into(got)):  # and its place is kept from here on
        await eventually(lambda: got[5:] == ["door.missed"])


async def test_a_change_cut_short_goes_on_where_it_was(relay: Relay) -> None:
    """Two changes and a stop before anything is handled: what each pattern didn't cover then stays unread."""
    got: list[str] = []
    async with reading(relay, ALERTS, into(got)):
        pass
    await say(relay, "door.old", "alert.1")
    await relay._repoint(await relay.stream_for(ALL), "d", "demo.*.*.*", keep=True)
    await say(relay, "door.2", "alert.3")
    await relay._repoint(await relay.stream_for(ALL), "d", "demo.lake.>", keep=True)
    await say(relay, "door.4")
    async with reading(relay, "demo.lake.>", into(got)):
        await eventually(lambda: "door.4" in got)
    assert got == ["alert.1", "door.2", "alert.3", "door.4"]


async def test_a_message_in_hand_when_the_reader_died_comes_again(relay: Relay) -> None:
    got: list[str] = []
    stuck = asyncio.Event()

    async def hang(env: Envelope) -> None:
        stuck.set()
        await asyncio.Event().wait()

    async with reading(relay, ALERTS, hang, ack_wait=1.0):
        await say(relay, "alert.1")
        await asyncio.wait_for(stuck.wait(), 5)
    async with reading(relay, ALL, into(got)):
        await say(relay, "door.2")  # heard at once, not after the one in hand
        await eventually(lambda: sorted(got) == ["alert.1", "door.2"])


async def test_with_all_a_changed_pattern_reads_from_the_start(relay: Relay) -> None:
    got: list[str] = []
    await say(relay, "door.old", "alert.1")
    async with reading(relay, ALERTS, into(got), deliver="all"):
        await eventually(lambda: got == ["alert.1"])
    async with reading(relay, DOORS, into(got), deliver="all"):
        await eventually(lambda: got == ["alert.1", "door.old"])


def pager(relay: Relay, got: list[str], *matches: str) -> NotifyBridge:
    def handler(req: httpx.Request) -> httpx.Response:
        got.append(str(json.loads(req.content)["title"]))
        return httpx.Response(200, json=[])

    spec = {
        "name": "pager",
        "type": "notify",
        "target": {"type": "homeassistant", "phones": {"adam": "phone"}},
        "routes": [{"match": m, "page": True} for m in matches],
    }
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
    return NotifyBridge(relay, BridgeConfig.model_validate(spec), client=client)


@contextlib.asynccontextmanager
async def running(url: str, make: Callable[[Relay], Any]) -> AsyncIterator[None]:
    """A bridge on a connection of its own, stopped with it, as when Relay restarts."""
    async with Relay("bridge", "lake", servers=[url]) as own:
        task = asyncio.create_task(make(own).run())
        await asyncio.sleep(0.5)
        assert not task.done()
        yield
        task.cancel()


async def names(relay: Relay) -> dict[str, str | None]:
    found = await relay.js.consumers_info(await relay.stream_for("demo.>"))
    return {c.name: c.config.filter_subject for c in found}


async def test_a_changed_page_route_still_pages(relay: Relay, nats_server: Server) -> None:
    got: list[str] = []
    async with running(nats_server.url, lambda r: pager(r, got, ALERTS)):
        await say(relay, "alert.1")
        await eventually(lambda: got == ["alert.1"])
    async with running(nats_server.url, lambda r: pager(r, got, DOORS)):
        await say(relay, "door.1")
        await eventually(lambda: got == ["alert.1", "door.1"])
        assert list((await names(relay)).values()) == [DOORS]


async def test_page_routes_in_another_order_lose_no_page(relay: Relay, nats_server: Server) -> None:
    got: list[str] = []

    async def one_left() -> bool:
        return list((await names(relay)).values()) == [DOORS]

    async with running(nats_server.url, lambda r: pager(r, got, ALERTS, DOORS)):
        pass
    await say(relay, "alert.missed", "door.missed")
    async with running(nats_server.url, lambda r: pager(r, got, "demo.*.sump.*", DOORS, ALERTS)):
        await eventually(lambda: sorted(got) == ["alert.missed", "door.missed"])
        await say(relay, "sump.1")
        await eventually(lambda: "sump.1" in got)
    async with running(nats_server.url, lambda r: pager(r, got, DOORS)):  # what no route needs is removed
        await eventually(one_left)
    assert len(got) == 3


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (["demo.*.alert.opened"], ["demo.*.sump.*", ALERTS]),  # one added above one that is changed
        (["demo.*.alert.opened", "demo.*.door.opened"], [DOORS, ALERTS]),  # both changed, in another order
        ([ALL], [ALERTS, DOORS]),  # split
        (["demo.*.alert.opened", "demo.*.door.opened"], [ALL]),  # merged
    ],
)
async def test_routes_changed_together_lose_repeat_and_replay_nothing(
    relay: Relay, nats_server: Server, before: list[str], after: list[str]
) -> None:
    got: list[str] = []
    waiting = ["alert.opened", "door.opened"] if len(before) > 1 or before == [ALL] else ["alert.opened"]
    async with running(nats_server.url, lambda r: pager(r, got, *before)):
        pass
    await say(relay, "door.old", *waiting) if before != [ALL] else await say(relay, *waiting)
    async with running(nats_server.url, lambda r: pager(r, got, *after)):
        await say(relay, "alert.new")
        await eventually(lambda: "alert.new" in got and len(got) > len(waiting))

        async def only_the_new() -> bool:
            return sorted(str(p) for p in (await names(relay)).values()) == sorted(after)

        await eventually(only_the_new)
    assert sorted(got) == sorted([*waiting, "alert.new"])


async def test_a_retired_route_stops_where_the_new_ones_start(relay: Relay, nats_server: Server) -> None:
    """The phone's far end is down through the restart: the page waits for it, and what comes meanwhile rings once."""
    got: list[str] = []
    down = True

    def make(r: Relay) -> NotifyBridge:
        b = pager(r, got, ALL)
        post = b._post

        async def flaky(*a: Any) -> None:
            if down:
                raise httpx.ConnectError("down")
            await post(*a)

        b._post = flaky  # type: ignore[method-assign]
        return b

    async with running(nats_server.url, lambda r: pager(r, got, ALERTS)):
        pass
    await say(relay, "alert.1")
    async with running(nats_server.url, make):
        await say(relay, "alert.2")
        await asyncio.sleep(0.5)
    async with running(nats_server.url, make):  # stopped before the old route was emptied
        down = False
        await eventually(lambda: len(got) >= 2, timeout=20)

        async def emptied() -> bool:
            return list((await names(relay)).values()) == [ALL]

        await eventually(emptied, timeout=20)
    assert sorted(got) == ["alert.1", "alert.2"]


async def test_a_changed_historian_route_is_written(relay: Relay, nats_server: Server) -> None:
    got: list[str] = []

    def historian(r: Relay, match: str) -> InfluxDbBridge:
        def handler(req: httpx.Request) -> httpx.Response:
            got.append(req.content.decode().split(",")[0])
            return httpx.Response(204)

        spec = {"name": "historian", "type": "influxdb", "routes": [{"match": match}]}
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
        return InfluxDbBridge(r, BridgeConfig.model_validate(spec), client=client)

    async with running(nats_server.url, lambda r: historian(r, ALERTS)):
        await relay.publish("demo.alert.a", {"value": 1})
        await eventually(lambda: got == ["demo.alert.a"])
    async with running(nats_server.url, lambda r: historian(r, DOORS)):
        await relay.publish("demo.door.a", {"value": 1})
        await eventually(lambda: got == ["demo.alert.a", "demo.door.a"])


async def test_a_changed_state_route_is_kept(relay: Relay, nats_server: Server) -> None:
    def config(match: str) -> Config:
        cfg = standalone_config(nats_server.url)
        cfg.state.routes = [StateRoute(match=match, ref="ref", value="value", default_component="level")]
        return cfg

    for match, kind in ((ALERTS, "demo.alert.a"), (DOORS, "demo.door.a")):
        svc = RelayService(config(match), Registry(mode="open"))
        await svc.start(guard=False)
        try:
            await relay.publish(kind, {"ref": kind, "value": 1})

            async def kept(svc: RelayService = svc, kind: str = kind) -> bool:
                return bool(await svc.relay.state(kind))

            await eventually(kept)
        finally:
            await svc.stop()


async def test_relay_stops_while_an_old_route_is_being_emptied(relay: Relay, nats_server: Server) -> None:
    async def fail(env: Envelope) -> None:
        raise RuntimeError("down")

    async with Relay("bridge", "lake", servers=[nats_server.url]) as own:
        await follow(own, "x", [ALERTS], fail, history=False)
    await say(relay, "alert.1")
    own = await Relay("bridge", "lake", servers=[nats_server.url]).connect()
    tasks = await follow(own, "x", [ALL], fail, history=False)
    await asyncio.wait_for(own.close(), 5)
    assert all(t.done() for t in tasks)
