"""Web push: what a browser's push service is sent, and that only the browser can read it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
import yaml
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from relay.app import Runtime, create_app
from relay.bridges.channels import Page, Undelivered, build
from relay.bridges.notify import NotifyBridge
from relay.bridges.webpush import WebPush, _point, b64, encrypt, unb64
from relay.config import Config, expand_env
from relay.reach import Reach
from relay.service import RelayService
from relay.store import MemoryStore

SECRET = "0" * 64
PAGE = Page("Freezer warm", "Kitchen 12 °F", "https://conn/m/#/case/7", "case-7", to="adam", priority="urgent")


class Browser:
    """A browser that turned notifications on: it alone has the private key."""

    def __init__(self, host: str = "web.push.apple.com") -> None:
        self.private, self.secret = ec.generate_private_key(ec.SECP256R1()), b"s" * 16
        self.address = f"https://{host}/QGuQ#k={b64(_point(self.private.public_key()))}&a={b64(self.secret)}&n=Adam%27s%20iPhone"

    def read(self, body: bytes) -> dict[str, Any]:
        def derive(material: bytes, salt: bytes, info: bytes, length: int) -> bytes:
            return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(material)

        salt, theirs, sealed = body[:16], body[21:86], body[86:]
        shared = self.private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        material = derive(shared, self.secret, b"WebPush: info\0" + _point(self.private.public_key()) + theirs, 32)
        key, nonce = (
            derive(material, salt, f"Content-Encoding: {x}\0".encode(), n) for x, n in (("aes128gcm", 16), ("nonce", 12))
        )
        words = AESGCM(key).decrypt(nonce, sealed, None)
        assert words[-1:] == b"\x02"
        got: dict[str, Any] = json.loads(words[:-1])
        return got


def channel(answer: int = 201, **options: Any) -> tuple[WebPush, list[httpx.Request]]:
    sent: list[httpx.Request] = []

    def service(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(answer)

    made = build("conn", {"type": "webpush", "key": SECRET} | options, httpx.AsyncClient(transport=httpx.MockTransport(service)))
    assert isinstance(made, WebPush)
    return made, sent


def test_the_standards_own_example() -> None:
    """RFC 8291, appendix A."""
    ours = ec.derive_private_key(int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    key = unb64("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4")
    got = encrypt(
        b"When I grow up, I want to be a watermelon",
        key,
        unb64("BTBZMqHH6r4Tts7J_aSIgg"),
        ours=ours,
        salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert b64(got) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQ"
        "pu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


async def test_only_the_browser_can_read_a_page_and_the_service_knows_who_sent_it() -> None:
    c, sent = channel()
    b = Browser()
    await c.send(PAGE, b.address)
    [req] = sent
    assert str(req.url) == "https://web.push.apple.com/QGuQ"  # the browser's keys stay here
    assert b"Freezer" not in req.content and "case-7" not in str(req.headers)
    assert b.read(req.content) == {
        "title": "Freezer warm",
        "body": "Kitchen 12 °F",
        "link": "https://conn/m/#/case/7",
        "tag": "case-7",
        "quiet": False,
    }
    assert req.headers["urgency"] == "high" and int(req.headers["ttl"]) > 0 and len(req.headers["topic"]) == 32
    token, public = req.headers["authorization"].removeprefix("vapid t=").split(", k=")
    assert public == c.offer()["key"]
    signer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(public))
    claims = jwt.decode(token, signer, algorithms=["ES256"], audience="https://web.push.apple.com")
    assert claims["sub"].startswith("https://")
    await c.send(PAGE, b.address)
    assert sent[1].headers["authorization"] == req.headers["authorization"]  # Apple refuses a new one each time


async def test_quiet_and_later_pages() -> None:
    c, sent = channel()
    b = Browser("fcm.googleapis.com")
    for more in ({"quiet": True}, {"quiet": True, "update": True}, {"quiet": True, "cleared": True}):
        await c.send(Page("Door", "Open", "", "case-7", to="adam", **more), b.address)  # type: ignore[arg-type]
    assert [b.read(r.content)["quiet"] for r in sent] == [True] * 3
    assert {r.headers["urgency"] for r in sent} == {"normal"}
    assert ["topic" in r.headers for r in sent] == [True, False, True]  # an update must not replace a page not yet delivered
    assert not c.shows(Page("t", "m", "", "x", withdraw=True))


async def test_long_words_still_fit() -> None:
    c, sent = channel()
    b = Browser()
    await c.send(Page("é" * 900, "€" * 5000, "https://conn/", "x"), b.address)
    assert len(sent[0].content) <= 4096
    assert b.read(sent[0].content)["body"].startswith("€€")


@pytest.mark.parametrize(
    ("answer", "says"), [(410, "turned off"), (404, "turned off"), (429, "answered 429"), (403, "answered 403")]
)
async def test_refusals(answer: int, says: str) -> None:
    c, _ = channel(answer)
    with pytest.raises(Undelivered, match=says) as e:
        await c.send(PAGE, Browser().address)
    assert "QGuQ" not in str(e.value)


def test_an_address_is_a_browser_at_a_push_service() -> None:
    c, _ = channel()
    good = Browser().address
    c.check_chosen(good)
    assert c.named(good) == "Adam's iPhone"
    for bad in (
        "",
        "adam",
        good.replace("https", "http"),
        good.replace("web.push.apple.com", "192.168.4.20"),
        good.replace("web.push.apple.com", "web.push.apple.com.evil.example"),
        good.replace("web.push.apple.com", "web.push.apple.com:8096"),
        good.replace("web.push.apple.com", "evil@web.push.apple.com"),
        good.replace("&a=", "&a=xx"),
        good.partition("#")[0],
        good + "é",
        good + "x" * 2000,
    ):
        with pytest.raises(ValueError, match="turn notifications on there again") as e:
            c.check_chosen(bad)
        assert "QGuQ" not in str(e.value)


async def test_a_browser_through_the_api(tmp_path: Path) -> None:
    """Turned on, tested and arrived, with a subscription as long as the makers give out."""
    spec: dict[str, Any] = {
        "name": "pager",
        "type": "notify",
        "channels": {"conn": {"type": "webpush", "key": SECRET}},
        "people": {},
    }
    spec["routes"] = [{"match": "work.*.page.*", "page": True}]
    cfg = Config.model_validate(
        {"store": f"sqlite:///{tmp_path}/relay.db", "bridges": [spec], "http": {"console": False, "token": "t"}}
    )
    rt, sent = Runtime(cfg, RelayService(cfg)), []

    def service(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(201)

    rt.service.reach().pager.channels["conn"].client = httpx.AsyncClient(transport=httpx.MockTransport(service))  # type: ignore[attr-defined]
    b = Browser()
    address = b.address.replace("QGuQ", "Q" * 400)
    transport = httpx.ASGITransport(app=create_app(cfg, rt, start=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://relay", headers={"Authorization": "Bearer t"}) as c:
        [offered] = (await c.get("/api/reach/adam")).json()["channels"]
        assert offered["type"] == "webpush" and len(unb64(offered["key"])) == 65
        ways = {"ways": [{"channel": "conn", "address": address, "when": "always"}]}
        r = await c.put("/api/reach/adam", params={"by": "adam", "version": 0}, json=ways)
        assert r.status_code == 200, r.text
        test = (await c.post("/api/reach/adam/test", json={"by": "adam", "channel": "conn", "address": address})).json()
        assert test["sent"] and b.read(sent[0].content)["title"] == "Test page"
        await c.post("/api/reach/adam/arrived", json={"by": "adam", "test": test["test"]})
        [way] = (await c.get("/api/reach/adam")).json()["ways"]
        assert (way["name"], way["state"]) == ("Adam's iPhone", "confirmed")
        assert address not in (await c.get("/api/reach")).text


async def test_the_key() -> None:
    assert channel()[0].offer() == channel()[0].offer() != channel(key="1" * 64)[0].offer()
    with pytest.raises(ValueError, match="too short"):
        channel(key="short")
    without, sent = channel(key="")
    assert not without.open  # so nobody is offered what can't work, and a config without the key still loads
    with pytest.raises(Undelivered, match="WEBPUSH_KEY"):
        await without.send(PAGE, Browser().address)
    assert sent == []


@pytest.mark.parametrize("key", ["", SECRET])
async def test_the_other_house_pages_the_phone_unless_the_browser_takes_it(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shipped leaf's own page, that the lake is gone. An empty key in leaf.env leaves it to the phone."""
    monkeypatch.setenv("HEWIE_WATCHES_LAKE", "true")
    monkeypatch.setenv("WEBPUSH_KEY", key)
    monkeypatch.setenv("HEWIE_HA_TOKEN", "t")
    raw = yaml.safe_load((Path(__file__).parent.parent / "deploy" / "relay.leaf.yaml").read_text())
    [spec] = [b for b in Config.model_validate(expand_env(raw)).bridges if b.type == "notify"]
    went: list[str] = []

    def far(req: httpx.Request) -> httpx.Response:
        went.append(req.url.host)
        return httpx.Response(201 if req.url.host == "web.push.apple.com" else 200)

    bridge = NotifyBridge(None, spec, client=httpx.AsyncClient(transport=httpx.MockTransport(far)))  # type: ignore[arg-type]
    bridge.store = MemoryStore()
    ways = [{"channel": "homeassistant", "address": "mobile_app_at_the_lake"}, {"channel": "conn", "address": Browser().address}]
    Reach(bridge, bridge.store, hub="lake").adopt({"adam": {"ways": [w | {"when": "always"} for w in ways], "by": "adam"}})
    if key:
        await bridge.send(PAGE, set(), {})
        assert went == ["web.push.apple.com"]
    else:
        with pytest.raises(Undelivered, match="WEBPUSH_KEY"):
            await bridge.send(PAGE, set(), {})
        assert went == ["homeassistant.local"]
