"""The notify bridge: pages Dispatch wrote and addressed, on people's phones."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from conftest import Server, standalone_config

from relay import Envelope, Reject, Relay, Source
from relay.bridges.channels import Undelivered
from relay.bridges.notify import NotifyBridge
from relay.config import BridgeConfig
from relay.registry import Registry
from relay.service import RelayService

HA: dict[str, Any] = {"type": "homeassistant", "phones": {"adam": ["adams_phone", "adams_watch"], "kate": "kates_phone"}}
SPEC: dict[str, Any] = {
    "name": "pager",
    "type": "notify",
    "target": HA,
    "settle_s": 0.3,
    "links": {
        "case": "http://conn/m/#/case/{case_id}",
        "triage": "http://conn/m/#/",
        "command": "http://conn/m/#/command/{command_id}",
    },
    "routes": [{"match": "work.*.page.*", "page": True}],
}


def bridge(got: list[tuple[str, dict[str, Any]]], relay: Relay | None = None, **spec: Any) -> NotifyBridge:
    def handler(req: httpx.Request) -> httpx.Response:
        got.append((req.url.path.rsplit("/", 1)[-1], json.loads(req.content)))
        return httpx.Response(200, json=[])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
    return NotifyBridge(relay, BridgeConfig.model_validate(SPEC | spec), client=client)  # type: ignore[arg-type]


def page(event: str = "requested", *, ago: float = 0, **data: Any) -> Envelope:
    body = {
        "page_id": "p1",
        "tag": "case_1",
        "to": ["adam"],
        "title": "Freezer warm",
        "message": "High at lake",
        "about": "case",
        "reason": "new",
    }
    flags = {
        "case_id": "case_1",
        "priority": "high",
        "quiet": event != "requested",
        "withdraw": False,
        "final": event == "cleared",
    }
    at = (datetime.now(UTC) - timedelta(seconds=ago)).isoformat()
    source = Source(service="dispatch", site="lake")
    return Envelope(source=source, kind=f"work.page.{event}", data=body | flags | {"at": at} | data)


async def test_a_page_goes_to_each_of_the_persons_phones() -> None:
    got: list[Any] = []
    await bridge(got).handle(page())
    assert [service for service, _ in got] == ["adams_phone", "adams_watch"]
    body = got[0][1]
    assert body["title"] == "Freezer warm" and body["message"] == "High at lake"
    assert body["data"]["url"] == "http://conn/m/#/case/case_1" and body["data"]["tag"] == "case_1"
    assert body["data"]["push"] == {"interruption-level": "time-sensitive"}


async def test_the_link_follows_what_the_page_is_about() -> None:
    got: list[Any] = []
    b = bridge(got)
    await b.handle(page(to=["kate"], about="triage"))
    await b.handle(page(to=["kate"], about="command", command_id="cmd_1"))
    assert [x["data"]["url"] for _, x in got] == ["http://conn/m/#/", "http://conn/m/#/command/cmd_1"]


async def test_a_note_is_quiet_and_a_withdrawn_page_is_taken_away() -> None:
    got: list[Any] = []
    b = bridge(got)
    await b.handle(page("cleared", to=["kate"], title="Cleared: Freezer warm"))
    await b.handle(page("cleared", to=["kate"], withdraw=True))
    assert got[0][1]["data"]["push"] == {"interruption-level": "passive"}
    assert got[1][1] == {"message": "clear_notification", "data": {"tag": "case_1"}}


async def test_someone_without_a_phone_is_a_dead_letter_not_a_silence() -> None:
    with pytest.raises(Reject, match="no phone for zoe"):
        await bridge([]).handle(page(to=["zoe"]))
    got: list[Any] = []
    await bridge(got, target=HA | {"services": ["house"]}).handle(page(to=["zoe"]))  # a shared phone, if there is one
    assert [s for s, _ in got] == ["house"]


async def test_an_exercise_never_reaches_someone_it_doesnt_name() -> None:
    got: list[Any] = []
    shared = bridge(got, target=HA | {"services": ["house"]})
    await shared.handle(page(to=["sim_ana"], exercise=True))
    assert got == [], "somebody made up has no phone, and the house's isn't theirs"
    await shared.handle(page(to=["sim_ana", "kate"], exercise=True))
    assert [s for s, _ in got] == ["kates_phone"], "a real person who plays has theirs"
    await bridge(got).handle(page(to=["sim_ana"], exercise=True))  # nor is it a dead letter
    assert len(got) == 1


async def test_what_someone_chose_at_the_hub_has_nobody_elses_phone_behind_it_in_an_exercise() -> None:
    b = bridge([], target=HA | {"services": ["house"]}, from_hub=["homeassistant"])
    kept = [{"channel": "homeassistant", "address": "anas_phone", "when": "always"}]
    assert [w.address for w in b.chosen("ana", kept)] == ["anas_phone", "house"]
    assert [w.address for w in b.chosen("ana", kept, exercise=True)] == ["anas_phone"]


async def test_a_message_from_an_exercise_is_no_page_for_everyone() -> None:
    got: list[Any] = []
    b = bridge(got, target=HA | {"services": ["house"]}, routes=[{"match": "work.*.case.opened", "title": "{title}"}])
    opened = page(title="Glide slope out").model_copy(update={"kind": "work.case.opened"})
    await b.handle(opened.model_copy(update={"id": "e2", "data": opened.data | {"exercise": True}}))
    assert got == []
    await b.handle(opened)
    assert [s for s, _ in got] == ["house"]


async def test_one_bad_phone_silences_nobody_and_a_retry_rings_only_who_was_missed() -> None:
    got: list[str] = []
    down = {"adams_phone"}

    def handler(req: httpx.Request) -> httpx.Response:
        service = req.url.path.rsplit("/", 1)[-1]
        if service in down:
            return httpx.Response(500)
        got.append(service)
        return httpx.Response(200, json=[])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
    b = NotifyBridge(None, BridgeConfig.model_validate(SPEC), client=client)  # type: ignore[arg-type]

    async def nothing_later(env: Envelope) -> list[Envelope]:
        return []

    b._after = nothing_later  # type: ignore[method-assign]
    env = page(to=["zoe", "adam", "kate"])  # zoe has no phone
    with pytest.raises(Undelivered, match="answered 500"):
        await b.handle(env)
    assert got == ["adams_watch", "kates_phone"]
    down.clear()
    with pytest.raises(Reject, match="no phone for zoe"):
        await b.handle(env)
    assert got == ["adams_watch", "kates_phone", "adams_phone"]


async def test_a_retried_page_that_is_over_by_then_doesnt_ring() -> None:
    got: list[str] = []
    down = True

    def handler(req: httpx.Request) -> httpx.Response:
        if down:
            return httpx.Response(500)
        got.append(json.loads(req.content)["title"])
        return httpx.Response(200, json=[])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
    b = NotifyBridge(None, BridgeConfig.model_validate(SPEC), client=client)  # type: ignore[arg-type]
    first, note = page(to=["kate"]), page("cleared", to=["kate"], title="Cleared: Freezer warm")

    async def the_note(env: Envelope) -> list[Envelope]:
        return [note]

    b._after = the_note  # type: ignore[method-assign]
    with pytest.raises(Undelivered, match="answered 500"):
        await b.handle(first)
    down = False
    await b.handle(note)
    await b.handle(first)
    assert got == ["Cleared: Freezer warm"]


async def test_a_message_that_isnt_a_page_is_left_alone() -> None:
    got: list[Any] = []
    env = page().model_copy(update={"data": {"page_id": "p1", "reason": "new"}})  # work.page.unrouted has no ``to``
    await bridge(got).handle(env)
    assert got == []


async def test_a_webhook_target_posts_json_in_any_shape() -> None:
    got: list[Any] = []
    target = {"type": "webhook", "url": "http://far/hook", "phones": {"jo": "field-oncall"}}
    await bridge(got, target=target).handle(page(to=["jo"]))
    assert got[0][1] | {"to": "jo", "address": "field-oncall", "tag": "case_1", "quiet": False} == got[0][1]
    shape = {"topic": "{address}", "text": "{title}: {message}", "silent": "{quiet}", "actions": [{"url": "{link}"}]}
    await bridge(got, target=target | {"body": shape}).handle(page(to=["jo"]))
    assert got[1][1] == {
        "topic": "field-oncall",
        "text": "Freezer warm: High at lake",
        "silent": False,
        "actions": [{"url": "http://conn/m/#/case/case_1"}],
    }


async def test_a_pager_that_cant_withdraw_isnt_sent_a_withdrawal() -> None:
    got: list[Any] = []
    target: dict[str, Any] = {"type": "webhook", "url": "http://far/hook", "phones": {"jo": "field-oncall"}}
    gone = page("cleared", to=["jo"], withdraw=True)
    await bridge(got, target=target | {"body": {"text": "{title}"}}).handle(gone)
    assert got == []
    await bridge(got, target=target | {"body": {"text": "{title}", "delete": "{withdraw}"}}).handle(gone)
    assert got[0][1]["delete"] is True
    await bridge(got, target=target).handle(gone)
    assert got[1][1]["withdraw"] is True


def test_a_bad_target_is_refused() -> None:
    with pytest.raises(ValueError, match="needs 'url'"):
        bridge([], target={"type": "webhook"})
    with pytest.raises(ValueError, match="not supported"):
        bridge([], target={"type": "carrier-pigeon"})


async def test_a_late_page_that_is_over_is_only_its_note(nats_server: Server) -> None:
    """The pager was down while an alarm came and went: one short note, not a page and then a note."""
    cfg = standalone_config(nats_server.url)
    cfg.topology.domains["work"] = cfg.topology.domains["demo"]
    svc = RelayService(cfg, Registry(mode="open"))
    await svc.start(guard=False)
    got: list[Any] = []
    b = bridge(got, svc.relay)
    try:
        sent = [
            page(ago=600),
            page("cleared", ago=300, title="Cleared: Freezer warm"),
            page(ago=600, tag="case_2", title="Sump high"),  # still open, and since updated without a sound: it rings
            page("updated", ago=500, tag="case_2", title="Sump high, with 2 knock-on alarms"),
            page(ago=600, tag="case_3", title="Battery low"),  # up a level: adam is rung once, kate too
            page(ago=300, tag="case_3", title="Unanswered: Battery low", to=["adam", "kate"]),
        ]
        for env in sent:
            env.source = svc.relay.source
            await svc.relay.publish_envelope(env)
        for env in sent:
            await asyncio.wait_for(b.handle(env), 10)
        assert [(who, x["title"]) for who, x in got if who != "adams_watch"] == [
            ("adams_phone", "Cleared: Freezer warm"),
            ("adams_phone", "Sump high"),
            ("adams_phone", "Sump high, with 2 knock-on alarms"),
            ("adams_phone", "Unanswered: Battery low"),
            ("kates_phone", "Unanswered: Battery low"),
        ]
    finally:
        await svc.stop()
