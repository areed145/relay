"""The client SDK against a real nats-server with JetStream."""

from __future__ import annotations

import asyncio
import traceback

import pytest
from conftest import Server, eventually, standalone_config

from relay import Envelope, Registry, Reject, Relay, RelayError, RemoteError, ValidationFailed
from relay.client import _whole, shown
from relay.service import RelayService
from relay.topology import apply


@pytest.mark.parametrize(("address", "safe"), [
    ("nats://hub:4222", "nats://hub:4222"),
    ("nats://relay:s3cret@hub:4222", "nats://hub:4222"),
    ("nats://s3cret@hub:4222", "nats://hub:4222"),
    ("tls://relay:s3/c@ret@hub:4222", "tls://hub:4222"),
    ("relay:s3cret@hub:4222", "hub:4222"),
    ("nats://relay:s3cret@a:4222,nats://relay:s3cret@b:4222", "nats://b:4222"),
])
def test_an_address_is_shown_without_its_password(address: str, safe: str) -> None:
    assert shown([address]) == [safe]


async def test_a_failed_connection_and_the_nodes_info_keep_the_password_out() -> None:
    cfg = standalone_config("nats://relay:s3cret@127.0.0.1:1")
    with pytest.raises(RelayError, match="cannot reach NATS at nats://127.0.0.1:1 after"):
        await Relay.from_config(cfg).connect(wait=0.2)
    assert RelayService(cfg).info()["nats"]["servers"] == ["nats://127.0.0.1:1"]


@pytest.mark.parametrize("password", ["s3cret/x", "s3cret#x", "s3cret?x", "123/s3cret"])
async def test_a_password_that_breaks_the_address_isnt_shown(password: str) -> None:
    with pytest.raises(RelayError, match="address 1 of 1 isn't valid.*write / as %2F") as e:
        await Relay("t", "lake", servers=[f"nats://relay:{password}@hub:4222"]).connect(wait=0.2)
    assert "s3cret" not in "".join(traceback.format_exception(e.value))


@pytest.mark.parametrize(
    "address", ["hub", "hub:4222", "nats://hub:4222/", "nats://[::1]:4222", "ws://hub:80/nats", "u:p%2F@hub:1"]
)
def test_a_good_address_is_whole(address: str) -> None:
    assert _whole(address)


async def node(srv: Server, registry: Registry, service: str = "test") -> Relay:
    relay = await Relay.from_config(standalone_config(srv.url), registry, service=service).connect()
    await apply(relay.js, standalone_config(srv.url))
    return relay


async def test_publish_checks_schema_before_sending(nats_server: Server, registry: Registry) -> None:
    async with await node(nats_server, registry) as relay:
        env = await relay.publish("demo.reading.taken", {"sensor": "t1", "value": 1.0, "unit": "C"})
        assert env.schema_version == 2 and env.sent is not None
        with pytest.raises(ValidationFailed):
            await relay.publish("demo.reading.taken", {"sensor": "t1"})
        with pytest.raises(RelayError, match="cannot publish as site"):
            await relay.publish_envelope(env.model_copy(update={"source": env.source.model_copy(update={"site": "x"})}))
        stored = await relay.replay("demo.*.reading.taken")
        assert [e.id for e in stored] == [env.id]


async def test_a_replay_waits_for_the_domains_stream_to_have_what_the_sites_own_has(
    nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NATS starts to copy from the site's stream a tenth of a second or more after the streams are made (#295)."""
    async with await node(nats_server, registry) as relay:
        sent = [await relay.publish("demo.reading.taken", {"sensor": "t1", "value": float(i), "unit": "C"}) for i in range(400)]
        demo = (await relay.js.stream_info("RELAY_DEMO")).config

        async def fresh() -> None:
            await relay.js.delete_stream("RELAY_DEMO")
            await relay.js.add_stream(demo)

        await fresh()
        assert [e.id for e in await relay.replay("demo.>", limit=1000)] == [e.id for e in sent]

        await fresh()
        monkeypatch.setattr("relay.client.GATHER_S", 0)
        with pytest.raises(RelayError, match="ask again"):  # rather than a part of it
            await relay.replay("demo.>")

        # A domain that keeps messages for less long than the site does has nothing to wait for.
        monkeypatch.setattr("relay.client.GATHER_S", 0.4)
        await eventually(lambda: _holds(relay, 400))
        await relay.js.purge_stream("RELAY_DEMO")
        assert await relay.replay("demo.>") == []


async def test_the_newest_of_a_rare_subject_are_found_however_much_came_after(nats_server: Server, registry: Registry) -> None:
    async with await node(nats_server, registry) as relay:

        async def fill(kind: str, n: int) -> list[str]:
            envs = [relay.envelope(kind, {"n": i}) for i in range(n)]
            for e in envs:
                await relay.js.publish(str(e.subject), e.encode(), headers=e.headers())
            return [e.id for e in envs]

        async def newest(pattern: str, limit: int) -> list[str]:
            return [e.id for e in await relay.replay(pattern, limit=limit, last=True)]

        assert await newest("demo.*.lock.changed", 5) == []
        rare = await fill("demo.lock.changed", 3)
        await fill("demo.other.said", 900)
        assert sorted(await newest("demo.*.lock.changed", 5)) == sorted(rare), "all there are"
        assert len(await newest("demo.*.lock.changed", 2)) == 2 and await newest("demo.*.never.said", 5) == []

        await fill("demo.lock.changed", 1500)
        last = await fill("demo.lock.changed", 5)
        await fill("demo.other.said", 300)
        assert await newest("demo.*.lock.changed", 5) == last
        start = await relay._before_newest("RELAY_DEMO", "demo.*.lock.changed", 5)
        assert await relay._count_from("RELAY_DEMO", "demo.*.lock.changed", start) <= 20, "it doesn't read the 1,500 for them"
        consumers = await relay.js.consumers_info("RELAY_DEMO")
        assert len(consumers) < 12, "counting leaves none behind"


async def _holds(relay: Relay, n: int) -> bool:
    return (await relay.js.stream_info("RELAY_DEMO")).state.messages == n


async def test_live_subscribe(nats_server: Server, registry: Registry) -> None:
    async with await node(nats_server, registry) as relay:
        got: list[Envelope] = []

        async def on(env: Envelope) -> None:
            got.append(env)

        await relay.subscribe("demo.>", on)
        await relay.publish("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"}, durable=False)
        await eventually(lambda: len(got) == 1)
        assert got[0].data["sensor"] == "a"


async def test_duplicates_are_stored_once(nats_server: Server, registry: Registry) -> None:
    async with await node(nats_server, registry) as relay:
        env = relay.envelope("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"})
        await relay.publish_envelope(env)
        await relay.publish_envelope(env)
        assert len(await relay.replay("demo.>")) == 1


async def test_durable_consumer_catches_up(nats_server: Server, registry: Registry) -> None:
    async with await node(nats_server, registry) as relay:
        seen: list[int] = []

        async def on(env: Envelope) -> None:
            seen.append(env.data["value"])

        task = await relay.consume("demo.*.reading.taken", "reader", on, deliver="all")
        await relay.publish("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"})
        await eventually(lambda: seen == [1])
        task.cancel()
        await asyncio.sleep(1.5)  # the reader is down; its last pull request expires
        for v in (2, 3):  # published while the reader is down
            await relay.publish("demo.reading.taken", {"sensor": "a", "value": v, "unit": "C"})
        await relay.consume("demo.*.reading.taken", "reader", on)
        await eventually(lambda: seen == [1, 2, 3])


async def test_failing_handler_goes_to_dead_letters(nats_server: Server, registry: Registry) -> None:
    cfg = standalone_config(nats_server.url)
    svc = RelayService(cfg, registry)
    await svc.start(guard=False)
    relay = svc.relay
    tries: list[str] = []

    async def boom(env: Envelope) -> None:
        tries.append(env.id)
        raise RuntimeError("cannot handle this")

    async def reject(env: Envelope) -> None:
        raise Reject("never")

    await relay.consume("demo.*.reading.taken", "fragile", boom, max_deliver=2, ack_wait=1)
    await relay.consume("demo.*.reading.taken", "picky", reject)
    env = await relay.publish("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"})
    await eventually(lambda: len(tries) == 2, timeout=15)

    async def two_letters() -> bool:
        return len(await svc.dead_letters()) == 2

    await eventually(two_letters, timeout=15)
    letters = await svc.dead_letters()
    assert {d["consumer"] for d in letters} == {"fragile", "picky"}
    assert all(d["id"] == env.id for d in letters)
    assert any("RuntimeError: cannot handle this" in d["reason"] for d in letters)
    await svc.stop()


async def test_messages_kept_apart_dont_wait_for_each_other(nats_server: Server, registry: Registry) -> None:
    """One sensor's handler takes far longer than the broker waits for an answer: the others carry on, its own next
    message waits its turn, and nothing is handled twice."""
    cfg = standalone_config(nats_server.url)
    svc = RelayService(cfg, registry)
    await svc.start(guard=False)
    began: list[tuple[str, int]] = []
    ended: list[tuple[str, int]] = []

    async def on(env: Envelope) -> None:
        what = (env.data["sensor"], env.data["value"])
        began.append(what)
        if what == ("slow", 1):
            await asyncio.sleep(4)
        ended.append(what)

    await svc.relay.consume(
        "demo.*.reading.taken", "apart", on, ack_wait=1, batch=4, apart=lambda env: str(env.data["sensor"])
    )
    for sensor, value in [("slow", 1), ("slow", 2), *((f"s{i}", 1) for i in range(8))]:
        await svc.relay.publish("demo.reading.taken", {"sensor": sensor, "value": value, "unit": "C"})
    await eventually(lambda: len(ended) == 8, timeout=3)
    assert ("slow", 2) not in began
    await eventually(lambda: len(ended) == 10, timeout=10)
    assert ended[-2:] == [("slow", 1), ("slow", 2)] and len(began) == len(set(began)) == 10
    await asyncio.sleep(1.5)
    assert len(began) == 10
    await svc.stop()


async def test_request_reply(nats_server: Server, registry: Registry) -> None:
    registry.register("demo.sum.requested", 1, {"type": "array", "items": {"type": "number"}})
    async with await node(nats_server, registry, "adder") as server, await node(nats_server, registry, "asker") as client:
        async def add(env: Envelope) -> float:
            if not env.data:
                raise ValueError("nothing to add")
            return float(sum(env.data))

        await server.serve("demo.sum.requested", add)
        reply = await client.request("demo.sum.requested", [1, 2, 3.5])
        assert reply.data == 6.5 and reply.source.service == "adder"
        assert reply.correlation is not None
        with pytest.raises(RemoteError, match="nothing to add"):
            await client.request("demo.sum.requested", [])
        # Requests are never stored: streams capture <domain>.>, requests travel on rpc.<...>
        assert await client.replay("demo.*.sum.requested") == []


async def test_guard_counts_traffic_and_parks_bad_messages(nats_server: Server, registry: Registry) -> None:
    cfg = standalone_config(nats_server.url)
    svc = RelayService(cfg, registry)
    await svc.start()
    await svc.publish("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"}, service="good")
    # A producer that skips the SDK's checks.
    rogue = Relay("rogue", "lake", servers=[nats_server.url], registry=None)
    await rogue.connect()
    await rogue.publish("demo.reading.taken", {"sensor": "a"}, schema=2)
    await eventually(lambda: sum(svc.traffic.counts.values()) == 2, timeout=15)
    table = {r["source"]: r for r in svc.traffic.table()}
    assert table["rogue@lake"]["rejected"] == 1 and table["good@lake"]["rejected"] == 0

    async def parked() -> bool:
        return any(d["consumer"] == "relay-guard-lake" for d in await svc.dead_letters())

    await eventually(parked, timeout=15)
    await rogue.close()
    await svc.stop()


async def test_service_views(nats_server: Server, registry: Registry) -> None:
    svc = RelayService(standalone_config(nats_server.url), registry)
    await svc.start(guard=False)
    await svc.publish("demo.reading.taken", {"sensor": "a", "value": 1, "unit": "C"})
    await svc.publish("ha.state.changed", {"entity_id": "light.porch", "new_state": {"state": "on"}})
    msgs = await svc.messages(">", limit=10)
    assert [m["kind"] for m in msgs] == ["demo.reading.taken", "ha.state.changed"]
    assert msgs[0]["subject"] == "demo.lake.reading.taken"
    names = {s["name"]: s for s in await svc.streams()}
    await eventually(lambda: True)
    assert names["SITE_LAKE"]["messages"] == 2
    assert {"RELAY_DEMO", "RELAY_HA", "RELAY_SIGINT", "RELAY_DLQ", "DLQ_LAKE"} <= set(names)
    await svc.relay.consume("ha.>", "watcher", _noop)
    assert any(c["name"] == "watcher" for c in await svc.consumers())
    assert svc.validate("demo.reading.taken", {"sensor": "a"})["ok"] is False
    await svc.stop()


async def _noop(env: Envelope) -> None:
    return None


async def test_everything_live_is_heard_once_whoever_else_reads_it(nats_server: Server, registry: Registry) -> None:
    """relay#162: `>` also matches the inboxes the broker delivers to, so each consumer and replay repeated a message."""
    heard: list[str] = []
    worked: list[str] = []

    async def hear(env: Envelope) -> None:
        heard.append(env.id)

    async def work(env: Envelope) -> None:
        worked.append(env.id)

    async with await node(nats_server, registry) as relay:
        await relay.consume("demo.>", "one", work)
        await relay.consume("demo.*.reading.>", "two", work)
        reading = {"sensor": "a", "value": 1, "unit": "C"}
        old = await relay.publish("demo.reading.taken", reading)
        await relay.subscribe(">", hear)
        stored = await relay.publish("demo.reading.taken", reading)
        await eventually(lambda: worked.count(stored.id) == 2)
        assert {e.id for e in await relay.replay("demo.>")} == {old.id, stored.id}
        live = await relay.publish("demo.reading.taken", reading, durable=False)
        await eventually(lambda: live.id in heard)
        assert heard == [stored.id, live.id]


async def test_a_request_from_another_site_is_no_false_claim(
    nats_server: Server, registry: Registry, caplog: pytest.LogCaptureFixture
) -> None:
    """relay#352: its subject names the site it is for, so every one of them logged a warning."""
    registry.register("demo.sum.requested", 1, {"type": "array", "items": {"type": "number"}})

    async def answer(env: Envelope) -> list[int]:
        return env.data

    async with await node(nats_server, registry) as relay:
        await relay.serve("demo.sum.requested", answer, site="elsewhere")
        await relay.request("demo.sum.requested", [1, 2], site="elsewhere")
    assert "claims" not in caplog.text
