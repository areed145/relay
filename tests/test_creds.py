"""Signing in to NATS with a credentials file, against a broker that knows only signed users (#184)."""

from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import nkeys
import pytest
from conftest import NATS_BIN, Server, free_port, write_conf

from relay.cli import main

NO_LIMIT = dict.fromkeys(("subs", "data", "payload"), -1)
ACCOUNT = NO_LIMIT | dict.fromkeys(("conn", "leaf", "imports", "exports"), -1) | {"wildcards": True}
STORAGE = dict.fromkeys(("mem_storage", "disk_storage", "streams", "consumer"), -1)


def key(prefix: int) -> nkeys.KeyPair:
    return nkeys.from_seed(nkeys.encode_seed(os.urandom(32), prefix))


def name(k: nkeys.KeyPair) -> str:
    return bytes(k.public_key).decode()


def signed(issuer: nkeys.KeyPair, subject: nkeys.KeyPair, what: str, **claims: Any) -> str:
    """A NATS JWT, as ``nsc`` makes them."""
    body = {"jti": name(subject), "iat": int(time.time()), "iss": name(issuer), "sub": name(subject), "name": what,
            "nats": {"type": what, "version": 2, **claims}}
    head, load = (base64.urlsafe_b64encode(json.dumps(x).encode()).rstrip(b"=")
                  for x in ({"typ": "JWT", "alg": "ed25519-nkey"}, body))
    sig = base64.urlsafe_b64encode(issuer.sign(head + b"." + load)).rstrip(b"=")
    return b".".join((head, load, sig)).decode()


@pytest.fixture
def signed_server(tmp_path: Path) -> Iterator[tuple[Server, Path]]:
    """A broker in operator mode, and the credentials file of a user it lets in."""
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    operator, system, account, user = (key(p) for p in (
        nkeys.PREFIX_BYTE_OPERATOR, nkeys.PREFIX_BYTE_ACCOUNT, nkeys.PREFIX_BYTE_ACCOUNT, nkeys.PREFIX_BYTE_USER))
    extra = f"""
operator: {signed(operator, operator, "operator")}
system_account: {name(system)}
resolver: MEMORY
resolver_preload: {{
  {name(system)}: {signed(operator, system, "account", limits=ACCOUNT)}
  {name(account)}: {signed(operator, account, "account", limits=ACCOUNT | STORAGE)}
}}
"""
    creds = tmp_path / "relay.creds"
    creds.write_text(f"""-----BEGIN NATS USER JWT-----
{signed(account, user, "user", pub={}, sub={}, **NO_LIMIT)}
------END NATS USER JWT------

-----BEGIN USER NKEY SEED-----
{bytes(user.seed).decode()}
------END USER NKEY SEED------
""")
    port = free_port()
    srv = Server("signed", write_conf(tmp_path, "signed", port, "lake", extra), port).start()
    yield srv, creds
    srv.stop()


def test_a_credentials_file_signs_in(
    signed_server: tuple[Server, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    srv, creds = signed_server
    f = tmp_path / "relay.yaml"
    f.write_text(f'site: lake\nstore: memory\nnats: {{servers: ["{srv.url}"]}}\n')
    assert main(["-c", str(f), "check"]) == 1  # without it, the broker lets nobody in
    monkeypatch.setenv("RELAY_NATS_CREDS", str(creds))
    capsys.readouterr()
    assert main(["-c", str(f), "check"]) == 0
    assert "connected" in capsys.readouterr().out
