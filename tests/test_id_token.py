"""The check of a person's sign-in that sync_devkit.py copies into every piece people sign in to."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from test_workspace import load

SOURCE = Path(__file__).parents[1] / "tools/devkit/shared/id_token.py"
ISSUER = "https://id.example.net"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def m() -> ModuleType:
    spec = importlib.util.spec_from_file_location("id_token", SOURCE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Pocket:
    """The provider's two public documents, and how often they were read."""

    def __init__(self) -> None:
        self.reads, self.down, self.issuer, self.kids = 0, False, ISSUER, ["k1"]

    def __call__(self, url: str) -> Any:
        if self.down:
            raise ConnectionError("down")
        if url.endswith("/openid-configuration"):
            self.reads += 1
            return {"issuer": self.issuer, "jwks_uri": f"{ISSUER}/jwks.json"}
        public = json.loads(RSAAlgorithm.to_jwk(KEY.public_key()))
        return {"keys": [*(public | {"kid": k} for k in self.kids), {"kty": "AKP", "kid": "future"}]}


def signed(name: str | None = "bea", key: Any = KEY, kid: str = "k1", alg: str = "RS256", **over: Any) -> str:
    t = int(time.time())
    claims = {"iss": ISSUER, "aud": "conn", "sub": "1", "iat": t, "exp": t + 3600, "preferred_username": name} | over
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=alg, headers={"kid": kid})


class Asked:
    """Either kind of provider, asked the same way."""

    def __init__(self, m: ModuleType, blocking: bool, pocket: Pocket) -> None:
        async def get(url: str) -> Any:
            return pocket(url)

        args = (ISSUER + "/", ["conn"], "preferred_username")
        self.of = m.BlockingProvider(*args, pocket) if blocking else m.Provider(*args, get)
        self.blocking = blocking

    async def person(self, token: str) -> str:
        got = self.of.person(token)
        return str((got if self.blocking else await got)[0])


@pytest.fixture(params=[False, True], ids=["async", "blocking"])
def blocking(request: pytest.FixtureRequest) -> bool:
    return bool(request.param)


async def test_only_a_good_sign_in_names_someone(m: ModuleType, blocking: bool) -> None:
    pocket = Pocket()
    who = Asked(m, blocking, pocket)
    assert await who.person(signed()) == "bea" and await who.person(signed(" bea ")) == "bea"
    pem = "a secret as long as an HMAC key has to be"
    bad = [signed(key=OTHER), signed(aud="x"), signed(iss="https://else.net"), signed(None), signed(" "), signed(exp=1),
           signed("agent:seer"), signed(" Service : conn"), signed(kid="k9"), signed(sub=None), signed(key=pem, alg="HS256"),
           signed(kid="future"), "junk", ""]  # fmt: skip
    for token in bad:
        with pytest.raises(m.SignInError):
            await who.person(token)
    assert pocket.reads == 1  # a made-up key id doesn't send every request to the provider


async def test_a_provider_that_cant_be_asked_is_not_a_bad_sign_in(m: ModuleType, blocking: bool) -> None:
    pocket = Pocket()
    who = Asked(m, blocking, pocket)
    pocket.down = True
    with pytest.raises(m.ProviderDown):
        await who.person(signed())
    pocket.down = False
    with pytest.raises(m.ProviderDown):  # left alone for a moment
        await who.person(signed())
    who.of._next, pocket.issuer = 0, "https://else.net"
    with pytest.raises(m.ProviderDown):
        await who.person(signed())
    who.of._next, pocket.issuer = 0, ISSUER
    assert await who.person(signed()) == "bea"


async def test_keys_are_read_again_and_a_withdrawn_one_stops_counting(m: ModuleType, blocking: bool) -> None:
    pocket = Pocket()
    who = Asked(m, blocking, pocket)
    assert await who.person(signed()) == "bea"
    who.of._read = who.of._next = float("-inf")  # an hour on
    pocket.down = True
    assert await who.person(signed()) == "bea"  # still down: the keys it has go on working
    pocket.down, pocket.kids, who.of._next = False, ["k2"], 0
    with pytest.raises(m.SignInError):
        await who.person(signed())
    assert await who.person(signed(kid="k2")) == "bea"


async def test_a_known_key_never_waits_for_a_slow_provider(m: ModuleType) -> None:
    pocket, slow = Pocket(), asyncio.Event()

    async def get(url: str) -> Any:
        if pocket.down:
            await slow.wait()
        return pocket(url)

    p = m.Provider(ISSUER, "conn", "preferred_username", get)
    await p.person(signed())
    pocket.down, p._next = True, 0
    stuck = asyncio.create_task(p.person(signed(kid="k9")))
    await asyncio.sleep(0.01)
    assert p._lock.locked()
    p._read = float("-inf")
    assert (await asyncio.wait_for(p.person(signed()), 1))[0] == "bea"
    slow.set()
    with pytest.raises(m.ProviderDown):
        await stuck


def test_a_known_key_never_waits_for_a_slow_provider_in_threads(m: ModuleType) -> None:
    pocket, slow, asked = Pocket(), threading.Event(), threading.Event()

    def get(url: str) -> Any:
        if pocket.down:
            asked.set()
            slow.wait(10)
        return pocket(url)

    p = m.BlockingProvider(ISSUER, "conn", "preferred_username", get)
    p.person(signed())
    pocket.down, p._next = True, 0
    stuck = threading.Thread(target=lambda: pytest.raises(m.ProviderDown, p.person, signed(kid="k9")))
    stuck.start()
    assert asked.wait(5)
    p._read = float("-inf")
    assert p.person(signed())[0] == "bea" and stuck.is_alive()
    slow.set()
    stuck.join(5)
    assert not stuck.is_alive()


def test_secrets_and_roles(m: ModuleType) -> None:
    assert m.same("a", "a") and not m.same("a", "b")
    assert not any(m.same(*x) for x in (("", ""), (None, None), ("", None), (None, "a")))
    named = {"house": ["ops", "lead"]}
    assert m.roles_in({"groups": ["house", "pool"]}, "groups", named) == ["lead", "ops", "pool"]
    assert m.roles_in({"groups": "pool"}, "groups", named) == ["pool"] and m.roles_in({}, "groups", named) == []


def test_a_piece_people_sign_in_to_gets_the_check(tmp_path: Path) -> None:
    kit = load()
    assert "src/seer/id_token.py" not in kit.wanted(tmp_path, kit.Piece("seer", 8104))
    assert kit.wanted(tmp_path, kit.PIECES["helm"])["src/helm/id_token.py"] == SOURCE.read_text()


def test_a_copy_made_by_hand_is_held_to_the_source(tmp_path: Path) -> None:
    kit = load()
    (tmp_path / "src/seer").mkdir(parents=True)
    (tmp_path / "src/seer/id_token.py").touch()
    assert kit.wanted(tmp_path, kit.Piece("seer", 8104))["src/seer/id_token.py"] == SOURCE.read_text()
