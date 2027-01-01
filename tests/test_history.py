"""How long history is kept, and that an old chain can still be read back (#212)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import yaml
from conftest import KINDS, ROOT, Server, eventually
from nats.errors import TimeoutError as NatsTimeout
from nats.js import JetStreamContext
from nats.js.errors import ServiceUnavailableError

from relay import RelayError, service, topology
from relay.config import Config, parse_duration
from relay.envelope import made_at, new_id
from relay.service import RelayService

CHAIN = ["sigint.alert.opened", "work.case.opened", "control.command.requested", "agents.answer.given", "work.case.closed"]
YEAR = timedelta(days=365)


def deployed(name: str) -> dict[str, dict[str, str]]:
    """The retention of each domain in a deploy file, as shipped."""
    domains: dict[str, dict[str, str]] = yaml.safe_load((ROOT / "deploy" / name).read_text())["topology"]["domains"]
    return domains


def config(url: str, domains: dict[str, dict[str, str]]) -> Config:
    return Config.model_validate({
        "site": "lake", "nats": {"servers": [url]}, "store": "memory",
        "registry": {"paths": [str(KINDS)], "mode": "open"}, "liveness": {"interval": "1h"},
        "topology": {"role": "standalone", "domains": domains},
    })


async def tell(svc: RelayService, kind: str, correlation: str | None) -> str:
    """One message of a chain, as the piece that owns it would send it; only the envelope matters here."""
    env = svc.relay.envelope(kind, {}, correlation=correlation)
    await svc.relay.js.publish(str(env.subject), env.encode(), headers=env.headers())
    return env.id


@pytest.mark.parametrize("name", ["relay.hub.yaml", "relay.leaf.yaml"])
def test_the_houses_keep_what_happened_for_years(name: str) -> None:
    kept = {d: parse_duration(r["max_age"]) for d, r in deployed(name).items() if d in ("sigint", "work", "control", "agents")}
    assert len(kept) == 4 and min(kept.values()) >= 5 * YEAR, kept


async def test_a_chain_older_than_90_days_is_read_back_whole(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hub's own retention on a clock where 90 days is two seconds."""
    scaled = {d: {"max_age": f"{max(1, round(parse_duration(r['max_age']) / timedelta(days=45)))}s"}
              for d, r in deployed("relay.hub.yaml").items() if d not in ("ha", "z2m")}  # fmt: skip
    monkeypatch.setattr(topology, "DUPLICATE_WINDOW", 1.0)  # NATS wants it no longer than the shortest retention
    svc = RelayService(config(nats_server.url, scaled | {"ha": {"max_age": "3s"}}))
    await svc.start()
    try:
        first = await tell(svc, CHAIN[0], None)
        for kind in CHAIN[1:]:
            await tell(svc, kind, first)
        await tell(svc, "ha.state.changed", first)
        for stream, n in {"SIGINT": 1, "WORK": 2, "CONTROL": 1, "AGENTS": 1}.items():
            await eventually(lambda s=stream, n=n: _ever(svc, f"RELAY_{s}", n))
        await eventually(lambda: _ever(svc, "RELAY_HA", 1))  # it arrived
        await eventually(lambda: _count(svc, "RELAY_HA", 0), timeout=8)  # and expired: 90 days have passed
        assert {m["kind"] for m in await svc.messages(">", correlation=first)} == set(CHAIN)
    finally:
        await svc.stop()


async def test_a_chain_is_found_behind_newer_messages(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    svc = RelayService(config(nats_server.url, {"work": {}, "sigint": {}}))
    await svc.start()
    try:
        first = await tell(svc, "sigint.alert.opened", None)
        case = f"case_{new_id()}"  # one a person opened: its own id is the correlation
        await tell(svc, "work.case.opened", first)
        await tell(svc, "work.case.opened", case)
        plain = svc.relay.envelope("work.case.message", {}, correlation=first)  # from something that sets no headers
        await svc.relay.js.publish(str(plain.subject), plain.encode())
        for _ in range(4100):
            env = svc.relay.envelope("work.case.updated", {})
            await svc.relay.nc.publish(str(env.subject), env.encode(), headers=env.headers())
        await svc.relay.nc.flush()
        await eventually(lambda: _count(svc, "RELAY_WORK", 4103))
        assert [m["kind"] for m in await svc.messages(">", correlation=first)] == [
            "sigint.alert.opened", "work.case.opened", "work.case.message"]
        assert len(await svc.messages("work.>", correlation=case)) == 1
        assert len(await svc.messages(">", correlation=first, since=datetime.now(UTC) - timedelta(hours=1))) == 3
        await tell(svc, "work.case.closed", first)  # past what is read from the start, but among the newest
        monkeypatch.setattr(service, "CHAIN_SCAN", 100)
        await eventually(lambda: _count(svc, "RELAY_WORK", 4104))
        assert len(await svc.messages(">", correlation=first)) == 4
        assert await svc.messages(">", correlation="not-a-ulid") == []
        await tell(svc, "work.case.opened", "legacy-1")  # an id that says no time is looked for among the newest
        await eventually(lambda: _count(svc, "RELAY_WORK", 4105))
        assert len(await svc.messages("work.>", correlation="legacy-1")) == 1

        async def slow(*_: object) -> None:
            raise NatsTimeout

        monkeypatch.setattr(JetStreamContext.PullSubscription, "consumer_info", slow)
        with pytest.raises(RelayError, match="ask again"):  # NATS didn't answer in time: a part isn't given as the whole
            await svc.messages(">", correlation=first)
    finally:
        await svc.stop()


async def test_a_chain_waits_for_its_newest_messages(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    """NATS starts to copy from the site's stream a tenth of a second or more after the streams are made."""
    svc = RelayService(config(nats_server.url, {d: {"max_age": "30d"} for d in ("work", "control")}))
    await svc.start()
    try:
        first = await tell(svc, "work.case.opened", None)
        for _ in range(3):
            await tell(svc, "control.command.requested", first)

        async def fresh() -> None:
            made = (await svc.relay.js.stream_info("RELAY_CONTROL")).config
            await svc.relay.js.delete_stream("RELAY_CONTROL")
            await svc.relay.js.add_stream(made)

        await fresh()
        assert len(await svc.messages(">", correlation=first)) == 4
        await fresh()
        monkeypatch.setattr("relay.client.GATHER_S", 0)
        with pytest.raises(RelayError, match="ask again"):
            await svc.messages(">", correlation=first)

        async def broken(*_: object, **__: object) -> None:
            raise ServiceUnavailableError

        monkeypatch.setattr(svc.relay.js, "stream_info", broken)
        for correlation in (first, None):
            with pytest.raises(RelayError, match="ServiceUnavailableError"):
                await svc.messages("work.>", correlation=correlation)
    finally:
        await svc.stop()


async def _count(svc: RelayService, stream: str, n: int) -> bool:
    return bool((await svc.relay.js.stream_info(stream)).state.messages == n)


async def _ever(svc: RelayService, stream: str, n: int) -> bool:
    """Whether a stream has held ``n`` messages, kept or not."""
    info = await svc.relay.js.stream_info(stream)
    assert info.config.first_seq  # where its numbers began
    return bool(info.state.last_seq - info.config.first_seq + 1 >= n)


def test_a_ulid_says_when_it_was_made() -> None:
    for ident in (new_id(), f"case_{new_id()}", new_id().lower()):
        at = made_at(ident)
        assert at is not None and abs(datetime.now(UTC) - at) < timedelta(seconds=5)
    for other in ("", "alert-1", "case_1", "Z" * 26, "0" * 26, "7" + "Z" * 25, "I" * 26, "01MAFF024VVCNJE5JN15GTJSY"):
        assert made_at(other) is None, other
