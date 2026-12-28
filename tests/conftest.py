from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from relay import Registry
from relay.config import Config
from relay.store import MemoryStore

ROOT = Path(__file__).resolve().parents[1]
NATS_BIN = os.environ.get("NATS_SERVER") or shutil.which("nats-server")

needs_nats = pytest.mark.skipif(NATS_BIN is None, reason="nats-server not on PATH (set NATS_SERVER)")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_port(port: int, timeout: float = 10.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    raise RuntimeError(f"port {port} never opened")


@dataclass
class Server:
    """One nats-server process with JetStream, restartable on the same ports and store."""

    name: str
    conf: Path
    port: int
    proc: subprocess.Popen[bytes] | None = None

    @property
    def url(self) -> str:
        return f"nats://127.0.0.1:{self.port}"

    def start(self) -> Server:
        assert NATS_BIN
        self.proc = subprocess.Popen([NATS_BIN, "-c", str(self.conf)], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        wait_port(self.port)
        return self

    def stop(self) -> None:
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None


def write_conf(tmp: Path, name: str, port: int, domain: str, extra: str = "") -> Path:
    store = tmp / f"{name}-js"
    conf = tmp / f"{name}.conf"
    conf.write_text(f"""
server_name: {name}
listen: 127.0.0.1:{port}
jetstream {{ store_dir: "{store}", domain: {domain} }}
{extra}
""")
    return conf


@pytest.fixture
def nats_server(tmp_path: Path) -> Iterator[Server]:
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    port = free_port()
    srv = Server("solo", write_conf(tmp_path, "solo", port, "lake"), port).start()
    yield srv
    srv.stop()


@dataclass
class Pair:
    hub: Server
    leaf: Server


@pytest.fixture
def hub_and_leaf(tmp_path: Path) -> Iterator[Pair]:
    """A hub (site lake) and a leaf node (site hewie) linked the way deploy/nats/*.conf link them."""
    yield from linked(tmp_path)


def linked(tmp_path: Path, accounts: str = "", user: str = "") -> Iterator[Pair]:
    """The two, with the hub's ``accounts`` if it has any, and the ``user:password@`` that the leaf links in as."""
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    hub_port, leaf_listen, leaf_port = free_port(), free_port(), free_port()
    hub = Server("hub", write_conf(tmp_path, "hub", hub_port, "lake",
                                   f"leafnodes {{ listen: 127.0.0.1:{leaf_listen} }}\n{accounts}"), hub_port).start()
    leaf = Server("leaf", write_conf(tmp_path, "leaf", leaf_port, "hewie",
                                     f'leafnodes {{ remotes: [{{ url: "nats-leaf://{user}127.0.0.1:{leaf_listen}" }}], '
                                     'reconnect: "1s" }'), leaf_port).start()
    yield Pair(hub, leaf)
    leaf.stop()
    hub.stop()


KINDS = ROOT / "examples" / "kinds"


@pytest.fixture
def registry() -> Registry:
    reg = Registry(MemoryStore())
    reg.load_files([KINDS])
    return reg


def standalone_config(url: str, site: str = "lake") -> Config:
    return Config.model_validate({
        "site": site, "nats": {"servers": [url]}, "store": "memory",
        "registry": {"paths": [str(KINDS)]},
        "topology": {"role": "standalone", "domains": {"ha": {}, "sigint": {}, "demo": {}, "z2m": {}}},
    })


async def eventually(check: object, timeout: float = 10.0, every: float = 0.1) -> None:
    """Await until ``check()`` (sync or async) is truthy."""
    end = time.monotonic() + timeout
    while True:
        r = check()  # type: ignore[operator]
        if asyncio.iscoroutine(r):
            r = await r
        if r:
            return
        if time.monotonic() > end:
            raise AssertionError("condition never became true")
        await asyncio.sleep(every)


@pytest.fixture
async def anyio_backend() -> AsyncIterator[str]:  # pragma: no cover - for plugins that look for it
    yield "asyncio"
