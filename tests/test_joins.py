"""A new site joins with a code that works once, and only after a person's yes (#874)."""

from __future__ import annotations

import importlib.util
import json
from datetime import timedelta
from typing import Any

import httpx
import pytest
from conftest import ROOT, free_port

from relay import joins
from relay.app import create_app
from relay.config import Config
from relay.envelope import utcnow
from relay.joins import Door, Joins, sign
from relay.reach import Changed
from relay.store import MemoryStore, SqliteStore

KEYS = {"key": "U" + "A" * 55, "readings_key": "U" + "B" * 55}
WANTS = KEYS | {"domains": ["ha", "z2m"], "alone": False, "reads": ["Home Assistant"], "machine": "barn-pi"}


def cfg(**more: Any) -> Config:
    own = {"people": ["jo"], "address": "mesa-hub", "command": "curl x | sh -s --", "tell": {"project": "farm"}} | more
    top = {"role": "hub", "sites": ["mesa", "far-shed"], "domains": {"ha": {}, "z2m": {}}}
    return Config.model_validate({"site": "mesa", "topology": top, "store": "memory", "joins": own, "http": {"token": "t"}})


class Machine:
    """A new machine with a line that somebody gave it."""

    def __init__(self, at: Joins, line: str) -> None:
        self.at, (self.key, self.secret) = at, line.split()[-1].split("-")

    def say(self, **said: Any) -> dict[str, Any] | None:
        body = json.dumps(said).encode()
        mine = sign(self.secret, b"ask", self.key.encode(), body)
        got = self.at.hear(self.key, mine, body)
        if got is None:
            return None
        assert got[1] == sign(self.secret, b"answer", mine.encode(), got[0])
        return dict(json.loads(got[0]))


@pytest.fixture
def at() -> Joins:
    return Joins(cfg(), MemoryStore())


def test_a_site_gets_in_with_its_code_and_a_persons_yes(at: Joins) -> None:
    new = at.invite("barn", by="jo")
    assert new["line"].startswith("curl x | sh -s -- mesa-hub:8097 ")
    assert "line" not in at.view()["joins"][0] and new["line"].split("-")[-1] not in json.dumps(at.view())
    barn = Machine(at, new["line"])
    said = barn.say()
    assert said and (said["status"], said["site"], said["hub"], said["tell"]) == ("invited", "barn", "mesa", {"project": "farm"})
    said = barn.say(join=WANTS)
    [row] = at.view()["joins"]
    assert said and said["status"] == "asked" and row["check"] == said["check"] and row["asked"]["domains"] == ["ha", "z2m"]
    assert at.approved() == []
    at.approve(new["id"], by="jo", seen=row["check"])
    [todo] = at.approved()
    assert todo["asked"]["key"] == KEYS["key"] and todo["decided_by"] == "jo"
    at.done(new["id"], None)
    said = barn.say()
    assert said and said["status"] == "joined" and at.approved() == []


def test_a_code_is_for_the_first_machine_that_uses_it(at: Joins) -> None:
    line = at.invite("barn", by="jo")["line"]
    barn, other = Machine(at, line), Machine(at, line)
    barn.say(join=WANTS)
    got = other.say(join=WANTS | {"key": "U" + "C" * 55})
    assert got and "Another machine" in got["problem"]
    assert at.view()["joins"][0]["asked"]["key"] == KEYS["key"]
    again = barn.say(join=WANTS)
    assert again and again["status"] == "asked"


def test_whoever_hasnt_the_secret_gets_nothing(at: Joins) -> None:
    line = at.invite("barn", by="jo")["line"]
    for wrong in (line[:-1] + ("A" if line[-1] != "A" else "B"), line.replace(line.split()[-1].split("-")[0], "ZZZZZZ")):
        assert Machine(at, wrong).say(join=WANTS) is None
    assert at.view()["joins"][0]["status"] == "invited"


def test_a_yes_is_to_what_the_person_saw(at: Joins) -> None:
    new = at.invite("barn", by="jo")
    barn = Machine(at, new["line"])
    barn.say(join=WANTS)
    saw = at.view()["joins"][0]["check"]
    barn.say(join=WANTS | {"alone": True})
    with pytest.raises(Changed, match="look again"):
        at.approve(new["id"], by="jo", seen=saw)


@pytest.mark.parametrize("by", ["", "sam", "agent:seer"])
def test_only_who_the_config_names_may(at: Joins, by: str) -> None:
    new = at.invite("barn", by="jo")
    Machine(at, new["line"]).say(join=WANTS)
    seen = at.view()["joins"][0]["check"]
    for does in (
        lambda: at.invite("mill", by=by),
        lambda: at.approve(new["id"], by=by, seen=seen),
        lambda: at.refuse(new["id"], by=by),
    ):
        with pytest.raises(PermissionError):
            does()


@pytest.mark.parametrize("site", ["Barn", "1barn", "home", "ba rn", ""])
def test_a_name_that_cant_be_a_site(at: Joins, site: str) -> None:
    with pytest.raises(ValueError, match="name"):
        at.invite(site, by="jo")


def test_a_name_has_one_site_and_one_code(at: Joins) -> None:
    for there in ("mesa", "far_shed"):
        with pytest.raises(Changed, match="already"):
            at.invite(there, by="jo")
    first = Machine(at, at.invite("barn", by="jo")["line"])
    second = Machine(at, at.invite("barn", by="jo")["line"])
    assert first.say(join=WANTS) is None and second.say(join=WANTS)
    with pytest.raises(Changed, match="asked to join"):
        at.invite("barn", by="jo")


def test_what_it_asks_for_is_held_to_what_the_hub_has(at: Joins) -> None:
    barn = Machine(at, at.invite("barn", by="jo")["line"])
    got = barn.say(join=WANTS | {"domains": ["ha", "smells"]})
    assert got and "doesn't carry smells" in got["problem"]
    for bad in ({"key": "x"}, {"readings_key": KEYS["key"]}, {"domains": "ha"}, {"domains": [1]}, {"alone": "yes"}):
        got = barn.say(join=WANTS | bad)
        assert got and "doesn't understand" in got["problem"], bad
    assert at.view()["joins"][0]["status"] == "invited"


def test_a_no_is_told_and_is_for_good(at: Joins) -> None:
    new = at.invite("barn", by="jo")
    barn = Machine(at, new["line"])
    barn.say(join=WANTS)
    at.refuse(new["id"], by="jo", reason="not that one")
    said = barn.say(join=WANTS)
    assert said and (said["status"], said["problem"]) == ("refused", "not that one")
    with pytest.raises(Changed):
        at.approve(new["id"], by="jo", seen=at.view()["joins"][0]["check"])
    called_off = at.invite("mill", by="jo")
    at.refuse(called_off["id"], by="jo")
    assert Machine(at, called_off["line"]).say() is None


def test_when_the_hub_doesnt_take_it_a_person_can_say_yes_again(at: Joins) -> None:
    new = at.invite("barn", by="jo")
    Machine(at, new["line"]).say(join=WANTS)
    seen = at.view()["joins"][0]["check"]
    at.approve(new["id"], by="jo", seen=seen)
    at.done(new["id"], "NATS didn't start")
    assert at.view()["joins"][0]["problem"] == "NATS didn't start" and at.approved() == []
    at.approve(new["id"], by="jo", seen=seen)
    assert len(at.approved()) == 1


def test_a_code_runs_out(at: Joins, monkeypatch: pytest.MonkeyPatch) -> None:
    barn = Machine(at, at.invite("barn", by="jo")["line"])
    later = utcnow() + timedelta(hours=25)
    monkeypatch.setattr(joins, "utcnow", lambda: later)
    assert barn.say(join=WANTS) is None and at.view()["joins"][0]["status"] == "expired"
    much_later = later + timedelta(days=91)
    monkeypatch.setattr(joins, "utcnow", lambda: much_later)
    assert at.view()["joins"] == []


def test_it_says_when_nothing_is_there_to_let_them_in(at: Joins, monkeypatch: pytest.MonkeyPatch) -> None:
    assert at.view()["problem"] is None
    at.seen -= 60
    assert "let-in" in at.view()["problem"]
    at.approved()
    assert at.view()["problem"] is None


def test_a_restart_forgets_nothing(tmp_path: Any) -> None:
    where = tmp_path / "relay.db"
    line = Joins(cfg(), SqliteStore(where)).invite("barn", by="jo")["line"]
    assert Machine(Joins(cfg(), SqliteStore(where)), line).say(join=WANTS)


async def test_the_door_answers_signed_questions_and_nothing_else() -> None:
    at, port = Joins(cfg(), MemoryStore()), free_port()
    line, door = at.invite("barn", by="jo")["line"], Door(at)
    await door.start("127.0.0.1", port)
    try:
        key, secret = line.split()[-1].split("-")
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as c:
            good = {"Relay-Signature": sign(secret, b"ask", key.encode(), b"{}")}
            got = await c.post(f"/join/{key}", content=b"{}", headers=good)
            assert got.json()["site"] == "barn" and got.headers["relay-signature"]
            assert (await c.post(f"/join/{key}", content=b'{"a": 1}', headers=good)).status_code == 404
            assert (await c.post(f"/join/{key}", content=b"x" * 9000, headers=good)).status_code == 413
            for path in ("/", "/docs", "/openapi.json", "/api/joins", "/healthz"):
                assert (await c.get(path)).status_code == 404
        second = Door(Joins(cfg(), MemoryStore()))
        await second.start("127.0.0.1", port)
        assert second.problem and str(port) in second.problem
    finally:
        await door.stop()


async def test_the_routes_need_the_token_and_say_no_as_the_others_do() -> None:
    app = create_app(cfg(), start=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://x") as c:
        assert (await c.get("/api/joins")).status_code == 401
        c.headers["Authorization"] = "Bearer t"
        got = await c.post("/api/joins?by=jo", json={"site": "barn"})
        assert got.status_code == 200 and got.json()["line"]
        assert (await c.post("/api/joins?by=sam", json={"site": "mill"})).status_code == 403
        assert (await c.post("/api/joins?by=jo", json={"site": "mesa"})).status_code == 409
        assert (await c.post("/api/joins?by=jo", json={"site": "No"})).status_code == 422
        assert (await c.post("/api/joins/NOPE/approve?by=jo", json={"check": ""})).status_code == 404
        assert (await c.get("/api/joins/approved")).json() == []
        assert (await c.get("/api/joins")).json()["people"] == ["jo"]
    plain = create_app(Config.model_validate({"site": "mesa", "store": "memory"}), start=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(plain), base_url="http://x") as c:
        assert (await c.get("/api/joins")).status_code == 404


def test_a_config_names_people_and_is_a_hubs() -> None:
    with pytest.raises(ValueError, match="only a person"):
        cfg(people=["agent:seer"])
    with pytest.raises(ValueError, match="joins is for a hub"):
        Config.model_validate(cfg().model_dump() | {"topology": {"role": "leaf", "hub_site": "x", "sites": ["mesa"]}})


def test_the_names_that_are_taken_are_the_installers() -> None:
    spec = importlib.util.spec_from_file_location("links_of_deploy", ROOT / "deploy/site/links.py")
    assert spec and spec.loader
    links = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(links)
    assert links.TAKEN == joins.TAKEN and (links.SITE.pattern, links.KEY.pattern) == (joins.SITE.pattern, joins.KEY.pattern)


def test_the_hubs_machine_isnt_missed_while_it_lets_one_in(at: Joins) -> None:
    new = at.invite("barn", by="jo")
    Machine(at, new["line"]).say(join=WANTS)
    at.approve(new["id"], by="jo", seen=at.view()["joins"][0]["check"])
    at.approved()
    at.seen -= 120  # the pieces there start again meanwhile, and it doesn't ask
    assert at.view()["problem"] is None
    at.seen -= 600
    assert "let-in" in at.view()["problem"]
    at.done(new["id"], None)
    assert at.view()["problem"] is None
