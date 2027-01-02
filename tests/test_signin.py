"""Who a request to the HTTP API is from: a person's own sign-in, or the shared token that says nothing."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from pydantic import ValidationError

from relay.app import create_app
from relay.config import Config, May, SignInConfig

ISSUER = "https://id.example.net"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SIGN_IN = {"issuer": ISSUER, "audience": ["ops-os"], "roles": {"house": ["watch", "kinds", "send"]}}
WATCH = "/api/pieces/local:dispatch"
Client = Callable[..., TestClient]


def signed(name: str = "bea", key: Any = KEY, **over: Any) -> dict[str, str]:
    t = int(time.time())
    claims: dict[str, Any] = {"iss": ISSUER, "aud": "ops-os", "sub": f"id-{name}", "iat": t, "exp": t + 3600,
                              "preferred_username": name, "groups": ["house"]} | over
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})}


SHARED = {"Authorization": "Bearer shared"}
GUEST: dict[str, Any] = {"groups": ["guests"]}


class Provider:
    down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": ISSUER, "jwks_uri": f"{ISSUER}/jwks.json"})
        return httpx.Response(200, json={"keys": [json.loads(RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1"}]})


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def client(provider: Provider, tmp_path: Path) -> Iterator[Client]:
    made: list[TestClient] = []

    def make(sign_in: dict[str, Any] | None = SIGN_IN, token: str | None = "shared", **more: Any) -> TestClient:
        cfg = Config.model_validate({
            "site": "local", "store": f"sqlite:///{tmp_path}/relay.db", "http": {"token": token}, "sign_in": sign_in,
            "pieces": {"watch": {"dispatch": {"url": "http://dispatch:8100"}}},
            "bridges": [{"name": "phones", "type": "notify", "people": {"bea": [{"push": "site-bea"}]},
                         "channels": {"push": {"type": "ntfy", "url": "https://ntfy.example"}}}]} | more)
        made.append(TestClient(create_app(cfg, start=False, transport=httpx.MockTransport(provider))))
        return made[-1]

    yield make
    for c in made:
        c.close()


def test_a_person_reads_with_their_own_sign_in(client: Client) -> None:
    c = client()
    assert c.get("/api/pieces", headers=signed()).status_code == 200
    assert c.get("/api/pieces", headers=signed(**GUEST)).status_code == 200
    assert c.get("/api/pieces").status_code == 401
    late = int(time.time()) - 600
    for bad in (signed(key=OTHER), signed(aud="another-app"), signed(iss="https://else.example"), signed(exp=late)):
        assert c.get("/api/pieces", headers=bad).status_code == 401


def test_a_change_takes_a_group_that_gives_it(client: Client) -> None:
    c = client()
    for call, url, body in (("PUT", WATCH + "?version=0", {"on": False}), ("DELETE", WATCH + "?version=0", None),
                            ("PUT", "/api/kinds/demo.reading.taken", {"schema": {}}),
                            ("POST", "/api/publish", {"kind": "demo.reading.taken", "data": {}})):
        r = c.request(call, url, json=body, headers=signed(**GUEST))
        assert r.status_code == 403 and "bea may not" in r.json()["detail"], (call, url, r.text)
    r = c.put(WATCH + "?version=0", json={"on": False}, headers=signed())
    assert r.status_code == 200 and r.json()["by"] == "bea", r.text


def test_nobody_acts_as_somebody_else(client: Client) -> None:
    c = client()
    r = c.put(WATCH + "?version=0&by=kim", json={"on": False}, headers=signed())
    assert r.status_code == 403 and "signed in as bea" in r.json()["detail"]
    ways = {"ways": [{"channel": "push", "address": "mine"}]}
    assert c.put("/api/reach/kim?version=0", json=ways, headers=signed()).status_code == 403
    assert c.put("/api/reach/kim?version=0&by=kim", json=ways, headers=signed()).status_code == 403
    assert c.post("/api/reach/kim/arrived", json={"by": "kim", "test": "x"}, headers=signed()).status_code == 403


def test_how_you_are_reached_is_yours_without_any_group(client: Client) -> None:
    c = client()
    ways = {"ways": [{"channel": "push", "address": "mine"}]}
    r = c.put("/api/reach/bea?version=0", json=ways, headers=signed(**GUEST))
    assert r.status_code == 200 and r.json()["version"] == 1, r.text
    assert c.delete("/api/reach/bea?version=1", headers=signed(**GUEST)).json()["version"] == 2


def test_the_shared_token_works_as_before_with_the_provider_down(client: Client, provider: Provider) -> None:
    provider.down = True
    c = client()
    assert c.get("/api/pieces", headers=SHARED).status_code == 200
    assert c.put(WATCH + "?version=0", json={"on": False}, headers=SHARED).status_code == 422  # it has to say who
    assert c.put(WATCH + "?version=0&by=kim", json={"on": False}, headers=SHARED).json()["by"] == "kim"
    assert c.get("/api/pieces", headers=signed()).status_code == 503


def test_without_sign_in_only_the_token_opens_it(client: Client) -> None:
    c = client(sign_in=None)
    assert c.get("/api/pieces", headers=signed()).status_code == 401
    assert c.get("/api/pieces", headers=SHARED).status_code == 200
    assert client(sign_in=None, token=None).get("/api/pieces").status_code == 200


def test_sign_in_alone_still_closes_it(client: Client) -> None:
    c = client(token=None)
    assert c.get("/api/pieces").status_code == 401
    assert c.get("/api/pieces", headers=signed()).status_code == 200


def test_a_role_it_does_not_know_is_refused() -> None:
    with pytest.raises(ValidationError):
        SignInConfig.model_validate(SIGN_IN | {"roles": {"house": ["everything"]}})
    assert SignInConfig.model_validate(SIGN_IN).roles["house"] == [May.WATCH, May.KINDS, May.SEND]


def test_adding_a_site_takes_a_group_with_sites_and_isnt_the_services(client: Client) -> None:
    roles = {"roles": {"house": ["sites"]}}
    hub = {"site": "mesa", "topology": {"role": "hub", "sites": ["mesa"], "domains": {"ha": {}}},
           "joins": {"people": ["jo"], "address": "mesa.lan", "command": "run"}}  # fmt: skip
    c = client(sign_in=SIGN_IN | roles, **hub)
    for url, body in (("", {"site": "barn"}), ("/x/approve", {"check": "x"}), ("/x/refuse", {})):
        r = c.post(f"/api/joins{url}", json=body, headers=signed(**GUEST))
        assert r.status_code == 403 and "'sites'" in r.json()["detail"], r.text
    r = c.post("/api/joins", json={"site": "barn"}, headers=signed())  # bea isn't in joins.people, and needn't be
    assert r.status_code == 200 and r.json()["by"] == "bea" and r.json()["line"].startswith("run mesa.lan:8097 "), r.text
    assert c.post("/api/joins?by=jo", json={"site": "mill"}, headers=signed()).status_code == 403
    assert c.post("/api/joins?by=bea", json={"site": "mill"}, headers=SHARED).status_code == 403  # nobody vouches for that name
    assert c.post(f"/api/joins/{r.json()['id']}/refuse", json={}, headers=signed()).json()["decided_by"] == "bea"
    assert c.get("/api/joins/approved", headers=signed()).status_code == 403
    assert c.post("/api/joins/x/done", json={}, headers=signed()).status_code == 403
    assert c.get("/api/joins/approved", headers=SHARED).json() == []


def test_the_terminal_console_knows_who_the_gateway_sends(client: Client) -> None:
    c = client()
    assert c.get("/terminal/session", headers=signed(**GUEST)).json() == {"ok": True, "name": "bea"}
    assert c.get("/terminal/session", headers=signed(key=OTHER)).status_code == 401
    assert c.get("/terminal/session", headers=SHARED).status_code == 401  # it goes on with its own sign-in, in a cookie
    assert client(sign_in=None).get("/terminal/session", headers=signed()).status_code == 401
