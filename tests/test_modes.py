"""A site's operating mode, from the reading that is it (#48)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from conftest import KINDS, Server, eventually

from relay import Envelope, Source
from relay.config import Config
from relay.envelope import utcnow
from relay.modes import ModeKeeper
from relay.service import RelayService

REF = "input_select.house_mode"
NAMES = ["home", "away", "asleep"]


def cfg(url: str = "nats://x", **over: Any) -> Config:
    return Config.model_validate(
        {
            "site": "lake",
            "nats": {"servers": [url]},
            "store": "memory",
            "registry": {"paths": [str(KINDS)]},
            "topology": {"role": "hub", "sites": ["lake", "hewie"], "domains": {"ha": {}}},
            "modes": {"lake": {"ref": REF}},
        }
        | over
    )


def said(mode: str | None, at: datetime, ref: str = REF, quality: str = "good", names: list[str] | None = None) -> Envelope:
    new = None if mode is None else {"state": mode, "attributes": {"options": names or NAMES}}
    data = {"entity_id": ref, "old_state": None, "new_state": new, "component": "input_select", "quality": quality}
    return Envelope(source=Source(service="home-assistant", site="lake"), kind="ha.state.changed", data=data, time=at)


@pytest.mark.parametrize(
    ("over", "why"),
    [
        ({"modes": {"ranch": {"ref": REF}}}, "not in topology.sites"),
        ({"state": {"enabled": False}}, "needs state.enabled"),
        ({"topology": {"role": "leaf", "hub_site": "hewie", "sites": ["lake", "hewie"], "domains": {"ha": {}}}}, "for the hub"),
    ],
)
def test_the_config_is_checked(over: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        cfg(**over)


async def test_a_change_of_mode_is_published_and_kept(nats_server: Server) -> None:
    svc, heard, t = RelayService(cfg(nats_server.url)), [], utcnow() - timedelta(hours=10)

    async def on(env: Envelope) -> None:
        heard.append(env)

    await svc.start(guard=False)
    try:
        await svc.relay.consume("relay.*.mode.*", "test-modes", on)
        assert await svc.site_modes() == []
        home, away = said("home", t), said("away", t + timedelta(hours=1))
        # the first is older than its component's expiry, as a state read again after a long quiet is: still the mode
        for env in (said("on", t, "light.porch"), home, away, said("away", t + timedelta(hours=2))):
            await svc.relay.publish_envelope(env)
        await eventually(lambda: len(heard) == 2)
        first, then = heard
        assert (then.kind, str(then.subject)) == ("relay.mode.changed", "relay.lake.mode.changed")
        assert (first.data["was"], first.data["mode"]) == (None, "home")
        since = (t + timedelta(hours=1)).isoformat()
        assert then.data.pop("said") > first.data.pop("said")
        assert then.data == {"site": "lake", "mode": "away", "was": "home", "since": since, "modes": NAMES, "ref": REF}
        assert then.causation == then.correlation == away.id
        [kept] = await svc.site_modes()
        assert kept.pop("said") and kept == {k: v for k, v in then.data.items() if k != "was"}
    finally:
        await svc.stop()


async def test_what_changes_a_mode_and_what_does_not(nats_server: Server) -> None:
    svc, t = RelayService(cfg(nats_server.url)), utcnow()
    await svc.start(guard=False)
    route = svc.cfg.state.routes[0]

    async def hear(env: Envelope, now: datetime | None = None) -> bool:
        return await svc.modes.heard(env, route, now or env.time)

    async def mode() -> Any:
        [m] = await svc.site_modes()
        return m["mode"], m["since"], m["modes"]

    def later(minutes: int) -> datetime:
        return t + timedelta(minutes=minutes)

    try:
        assert await hear(said("away", t))
        assert not await hear(said("unavailable", later(1), quality="bad"))  # Home Assistant is restarting
        assert not await hear(said("home", later(-5)))  # a late replay
        assert await mode() == ("away", t.isoformat(), NAMES)
        assert await hear(said("away", later(2), names=[*NAMES, "vacation"]))  # another name to choose from
        assert await mode() == ("away", t.isoformat(), [*NAMES, "vacation"])
        assert not await hear(said("away", later(20), names=[*NAMES, "vacation"]))
        assert not await hear(said("home", later(10)))  # delivered again, after it was away once more
        assert await svc.modes.say_again(later(60)) == 0 and await svc.modes.say_again(later(1500)) == 1  # after a day
        assert await svc.modes.say_again(later(1510)) == 0
        assert await mode() == ("away", t.isoformat(), [*NAMES, "vacation"])
        assert await hear(said(None, later(1501), quality="bad"))  # the helper was removed
        assert (await mode())[0] is None

        assert await hear(said("home", later(50000)), later(1502))  # its clock was a month ahead, once
        assert await mode() == ("home", later(1502).isoformat(), NAMES)
        assert await hear(said("away", later(1503)))

        svc.cfg.modes["lake"].ref = "input_select.other"  # another reading is the mode now: what the old one said isn't it
        assert await svc.site_modes() == []
    finally:
        await svc.stop()


async def test_a_mode_that_stays_is_said_again_each_day(nats_server: Server) -> None:
    svc, heard, t = RelayService(cfg(nats_server.url)), [], utcnow()

    async def on(env: Envelope) -> None:
        heard.append(env.data)

    await svc.start(guard=False)
    try:
        await svc.modes.heard(said("away", t - timedelta(days=3)), svc.cfg.state.routes[0], t - timedelta(days=3))
    finally:
        await svc.stop()
    again = RelayService(svc.cfg)
    await again.start(guard=False)
    try:
        await again.relay.consume("relay.*.mode.*", "test-modes", on, deliver="all")
        await eventually(lambda: len(heard) == 2)
        assert [(m["was"], m["mode"], m["since"]) for m in heard] == [
            (None, "away", (t - timedelta(days=3)).isoformat()),
            ("away", "away", (t - timedelta(days=3)).isoformat()),
        ]
        assert datetime.fromisoformat(heard[1]["said"]) >= t
    finally:
        await again.stop()
    assert all(task.done() for task in again.modes.tasks)


def well(mode: str, at: datetime, name: str = "gl_12", entity: str | None = "lt-gl12") -> Envelope:
    data = {"entity_id": f"well.{name}_mode", "component": "well", "new_state": {"state": mode}}
    source = Source(service="historian", site="lake")
    return Envelope(source=source, kind="ha.state.changed", data=data, time=at, entities=[entity] if entity else [])


THINGS = {
    "things": [{"ref": "input_select.nursery", "of": "lt-nursery"}, {"ref": "well.*_mode", "names": ["producing", "workover"]}]
}


async def test_a_thing_can_have_a_mode_of_its_own(nats_server: Server) -> None:
    svc, heard, t = RelayService(cfg(nats_server.url, modes={"lake": {"ref": REF} | THINGS})), [], utcnow() - timedelta(hours=10)

    async def on(env: Envelope) -> None:
        heard.append(env)

    await svc.start(guard=False)
    try:
        for noun in ("mode", "entity_mode"):
            await svc.relay.consume(f"relay.*.{noun}.*", f"test-{noun}", on)
        room = said("nap", t, "input_select.nursery", names=["nap", "awake"])
        work = well("workover", t + timedelta(hours=1))
        nobody = well("workover", t, "gl_99", None)  # it names no thing, so nobody knows whose it is
        for env in (said("home", t), well("producing", t), room, nobody, work, well("producing", t, "gl_13", "lt-gl13")):
            await svc.relay.publish_envelope(env)
        await eventually(lambda: len(heard) == 5)
        assert [m["mode"] for m in await svc.site_modes()] == ["home"]  # a thing's is never taken for its site's
        things = {m["entity"]: (m["mode"], m["modes"]) for m in await svc.thing_modes()}
        names = ["producing", "workover"]
        assert things.pop("lt-nursery") == ("nap", ["nap", "awake"])
        assert things == {"lt-gl12": ("workover", names), "lt-gl13": ("producing", names)}
        then = next(e for e in heard if e.data["mode"] == "workover")
        assert (then.kind, then.entities, then.causation) == ("relay.entity_mode.changed", ["lt-gl12"], work.id)
        assert (then.data["site"], then.data["entity"], then.data["was"]) == ("lake", "lt-gl12", "producing")
        assert [e.kind for e in heard if "entity" not in e.data] == ["relay.mode.changed"]
        assert await svc.modes.say_again(utcnow() + timedelta(days=2)) == 4  # each of them, once a day
    finally:
        await svc.stop()


async def test_a_thing_the_config_no_longer_names_has_no_mode(nats_server: Server) -> None:
    svc, heard, t = RelayService(cfg(nats_server.url, modes={"lake": THINGS})), [], utcnow()

    async def on(env: Envelope) -> None:
        heard.append(env.data)

    await svc.start(guard=False)
    try:
        await svc.modes.heard(well("workover", t), svc.cfg.state.routes[0])
        assert await svc.site_modes() == [] and len(await svc.thing_modes()) == 1
        await svc.relay.consume("relay.*.entity_mode.*", "test-gone", on, deliver="all")
        svc.cfg.modes["lake"].things.pop()
        assert await svc.thing_modes() == []
        for _ in range(2):
            await svc.modes.say_again()  # another reading may be about to say it, so for a day nobody knows
        await svc.modes.say_again(utcnow() + timedelta(days=1, minutes=1))
        await eventually(lambda: len(heard) == 3)
        assert [(d["mode"], d["was"], d.get("gone")) for d in heard[1:]] == [(None, "workover", None), (None, None, True)]
        assert await svc.modes.say_again(utcnow() + timedelta(days=3)) == 0 and len(heard) == 3  # said once
    finally:
        await svc.stop()


@pytest.mark.parametrize(
    ("mode", "why"), [({}, "needs a ref"), ({"things": [{"ref": "*.mode", "of": "lt-1"}]}, "may be many readings")]
)
def test_the_modes_of_things_are_checked(mode: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        cfg(modes={"lake": mode})


async def test_a_reading_may_be_the_mode_of_two_things_and_be_moved_to_another(nats_server: Server) -> None:
    things = [{"ref": "well.*_mode"}, {"ref": "well.pad_mode", "of": "lt-a"}, {"ref": "well.pad_mode", "of": "lt-b"}]
    svc, t = RelayService(cfg(nats_server.url, modes={"lake": {"things": things}})), utcnow() - timedelta(hours=1)
    await svc.start(guard=False)

    async def now() -> dict[str, Any]:
        return {m["entity"]: m["mode"] for m in await svc.thing_modes()}

    try:
        route = svc.cfg.state.routes[0]
        await svc.modes.heard(well("shut-in", t, "pad", None), route)
        assert await now() == {"lt-a": "shut-in", "lt-b": "shut-in"}
        old = well("workover", t)
        await svc.modes.heard(old, route)
        await svc.modes.heard(well("workover", t + timedelta(minutes=1), entity="lt-gl13"), route)
        moved = {"lt-a": "shut-in", "lt-b": "shut-in", "lt-gl12": None, "lt-gl13": "workover"}
        assert await now() == moved  # Lattice had the tag on the wrong well
        await svc.modes.heard(old, route)  # delivered again
        assert await now() == moved
        again = ModeKeeper(svc.relay, svc.cfg)  # after a restart
        await again.heard(well("workover", t - timedelta(minutes=1), entity="lt-gl14"), route)  # late, and never handled before
        assert await now() == moved
        await again.heard(well("producing", t + timedelta(minutes=2)), route)
        assert await now() == moved | {"lt-gl12": "producing", "lt-gl13": None}
    finally:
        await svc.stop()


async def test_a_thing_whose_mode_moves_to_another_reading_is_not_said_to_have_none(nats_server: Server) -> None:
    svc, heard, t = RelayService(cfg(nats_server.url, modes={"lake": THINGS})), [], utcnow()

    async def on(env: Envelope) -> None:
        heard.append(env.data)

    await svc.start(guard=False)
    try:
        await svc.relay.consume("relay.*.entity_mode.*", "test-moved", on)
        route, nursery = svc.cfg.state.routes[0], svc.cfg.modes["lake"].things[0]
        await svc.modes.heard(said("nap", t, "input_select.nursery"), route)
        nursery.ref = "input_select.nursery_2"
        for days in (0, 2, 4):
            await svc.modes.say_again(t + timedelta(days=days))
        assert await svc.thing_modes() == [] and await svc.modes.say_again(t + timedelta(days=5)) == 0
        await eventually(lambda: len(heard) == 5)  # what it was, and each day that nobody knows
        assert not any(d.get("gone") for d in heard)
        assert await svc.modes.heard(
            said("awake", t - timedelta(hours=1), "input_select.nursery_2"), route
        )  # said before the move
        assert [m["mode"] for m in await svc.thing_modes()] == ["awake"]
    finally:
        await svc.stop()
