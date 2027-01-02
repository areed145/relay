"""A site whose own pager can't send a page asks a neighbor's (#88)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from conftest import Server

from relay.bridges.channels import Undelivered
from relay.bridges.notify import NotifyBridge
from relay.client import Reject, Relay
from relay.config import BridgeConfig
from relay.envelope import Envelope, Source


class Site:
    def __init__(self, name: str, relay: Relay, neighbor: str, **spec: Any) -> None:
        self.rang: list[tuple[str, str]] = []
        self.internet = True
        given = {
            "name": "pager",
            "type": "notify",
            "channels": {"ntfy": {"type": "ntfy", "url": "http://far"}},
            "people": {"jo": {"ntfy": "jo"}},
            "routes": [{"match": "work.*.page.*", "page": True}],
            "neighbors": [neighbor],
        }
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.answer), base_url="http://far")
        self.relay, self.name = relay, name
        self.pager: Any = NotifyBridge(relay, BridgeConfig.model_validate(given | spec), client=client)
        self.pager._after = self.nothing_later  # a retry looks at what came after the page, and no stream is made here

    def answer(self, req: httpx.Request) -> httpx.Response:
        if not self.internet:
            raise httpx.ConnectError("no internet")
        said = json.loads(req.content)
        self.rang.append((said["topic"], said.get("title", "")))
        return httpx.Response(200, json={})

    def page(self, event: str = "requested", **data: Any) -> Envelope:
        body = {"tag": "case_1", "to": ["jo"], "title": "Freezer warm", "message": "High", "quiet": event != "requested"}
        return Envelope(source=Source(service="dispatch", site=self.name), kind=f"work.page.{event}", data=body | data)

    async def nothing_later(self, env: Envelope) -> list[Envelope]:
        return []


Make = Callable[..., Any]


@pytest.fixture
async def make(nats_server: Server) -> AsyncIterator[Make]:
    relays: list[Relay] = []

    async def one(name: str, neighbor: str, serves: bool = True, **spec: Any) -> Site:
        relay = await Relay("relay", name, servers=[nats_server.url]).connect()
        relays.append(relay)
        site = Site(name, relay, neighbor, **spec)
        if serves:
            await relay.serve("relay.page.send", site.pager.asked, at_once=True)
        return site

    yield one
    for r in relays:
        await r.close()


async def test_a_neighbor_sends_what_the_site_cant_and_only_that(make: Make) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    await shed.pager.handle(shed.page())
    assert (shed.rang, barn.rang) == ([("jo", "Freezer warm")], [])
    shed.internet = False
    await shed.pager.handle(shed.page(tag="case_2", title="Sump high"))  # and it isn't a fault, so it isn't tried again
    assert barn.rang == [("jo", "Sump high")]
    assert "sent_at" in shed.pager.describe()["channels"][1]
    await shed.pager.handle(shed.page("cleared", tag="case_2", title="Cleared"))
    assert barn.rang == [("jo", "Sump high"), ("jo", "Cleared")]
    shed.internet = True
    await shed.pager.handle(shed.page("cleared", title="Cleared too"))
    assert len(barn.rang) == 2  # that page never went there
    assert shed.rang[-1] == ("jo", "Cleared too")


async def test_one_nobody_can_send_is_tried_again_and_goes_round_in_no_circle(make: Make) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    shed.internet = barn.internet = False
    env = shed.page()
    with pytest.raises(Undelivered, match="ntfy"):
        await shed.pager.handle(env)
    assert "barn didn't send it either" in shed.pager.last["neighbor-barn"]["error"]
    assert "error" not in barn.pager.last["neighbor-shed"]
    barn.internet = True
    await shed.pager.handle(env)
    assert barn.rang == [("jo", "Freezer warm")]


async def test_a_retry_for_someone_else_rings_nobody_twice(make: Make) -> None:
    people = {"jo": {"ntfy": "jo"}, "kit": {"ntfy": "kit"}}
    shed, barn = await make("shed", "barn", people=people), await make("barn", "shed")  # the barn doesn't know kit
    shed.internet = False
    env = shed.page(to=["jo", "kit"])
    with pytest.raises(Undelivered):
        await shed.pager.handle(env)
    assert "no phone for kit" in shed.pager.last["neighbor-barn"]["error"]
    shed.internet = True
    await shed.pager.handle(env)
    assert (barn.rang, shed.rang) == ([("jo", "Freezer warm")], [("kit", "Freezer warm")])


async def test_a_neighbor_that_isnt_there_is_known_at_once(make: Make) -> None:
    shed = await make("shed", "barn")
    shed.internet = False
    with pytest.raises(Undelivered):
        await shed.pager.handle(shed.page())
    assert "barn didn't answer" in shed.pager.last["neighbor-barn"]["error"]


async def test_who_isnt_known_is_still_a_dead_letter(make: Make) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    with pytest.raises(Reject):
        await shed.pager.handle(shed.page(to=["nobody"]))
    assert barn.rang == []


async def test_a_site_isnt_its_own_neighbor(make: Make) -> None:
    with pytest.raises(ValueError, match="its own neighbor"):
        await make("shed", "shed")


async def test_what_follows_a_page_goes_where_the_page_is(make: Make) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    shed.internet = False
    await shed.pager.handle(shed.page())
    shed.internet = True
    await shed.pager.handle(shed.page("cleared", title="Cleared"))
    assert (shed.rang, barn.rang) == ([("jo", "Cleared")], [("jo", "Freezer warm"), ("jo", "Cleared")])


async def test_a_page_whose_answer_was_lost_rings_once(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    shed.internet = False
    env, request = shed.page(), shed.relay.request

    async def lost(*a: Any, **kw: Any) -> None:
        await request(*a, **kw)
        raise TimeoutError

    monkeypatch.setattr(shed.relay, "request", lost)
    with pytest.raises(Undelivered):
        await shed.pager.handle(env)
    monkeypatch.undo()
    await shed.pager.handle(env)
    assert barn.rang == [("jo", "Freezer warm")]


async def test_a_neighbor_doesnt_say_it_sent_what_it_couldnt(make: Make) -> None:
    shed, barn = await make("shed", "barn", people={"kit": {"ntfy": "kit"}}), await make("barn", "shed")
    shed.internet = False
    with pytest.raises(Undelivered):
        await shed.pager.handle(shed.page(to=["kit"], exercise=True))
    assert barn.rang == []


async def test_what_no_way_of_theirs_shows_isnt_passed_on(make: Make) -> None:
    posts = {"teams": {"type": "teams", "webhooks": {"room": "http://far/room"}}}
    shed, barn = await make("shed", "barn", channels=posts, people={"jo": {"teams": "room"}}), await make("barn", "shed")
    await shed.pager.handle(shed.page("updated"))
    await shed.pager.handle(shed.page("cleared", withdraw=True))
    assert barn.rang == []


async def test_it_says_whom_it_knows_and_pages_nobody(make: Make) -> None:
    shed, barn = await make("shed", "barn"), await make("barn", "shed")
    got = await shed.relay.request("relay.page.send", {"known": ["jo", "kit"]}, site="barn")
    assert got.data == {"unknown": ["kit"]} and barn.rang == []
