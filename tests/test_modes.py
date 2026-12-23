"""A site's operating mode, from the reading that is it (#48)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from conftest import KINDS, Server, eventually

from relay import Envelope, Source
from relay.config import Config
from relay.envelope import utcnow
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
