"""The lake house, simulated (sim/lake): the clock keeps its word, and the files it adds fit the lake's own."""

from __future__ import annotations

import os
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "sim" / "lake"
DAY = 86400

WAITS = """
import asyncio, datetime, threading, time
def took(wait):
    a, b = time.monotonic(), time.time()
    wait()
    return time.monotonic() - a, time.time() - b
lock = threading.Lock(); lock.acquire()
for wait in (
    lambda: time.sleep(30),
    lambda: threading.Event().wait(30),
    lambda: lock.acquire(timeout=30),
    lambda: asyncio.run(asyncio.sleep(30)),
):
    for s in took(wait):
        assert 30 <= s < 40, s
print(time.time(), datetime.datetime.now(datetime.timezone.utc).timestamp())
"""


@pytest.fixture(scope="module")
def clock(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if sys.platform != "linux" or not shutil.which("cc"):
        pytest.skip("the clock is built for Linux with a C compiler")
    out = tmp_path_factory.mktemp("clock") / "fastclock.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-o", out, SIM / "fastclock.c", "-ldl"], check=True)
    return out


def test_every_wait_ends_when_the_simulated_clock_says(clock: Path) -> None:
    real = int(time.time())
    env = {"LD_PRELOAD": str(clock), "FASTCLOCK_RATE": "60", "FASTCLOCK_REAL": str(real), "FASTCLOCK_SIM": str(real - DAY)}
    began = time.time()
    r = subprocess.run([sys.executable, "-c", WAITS], env=os.environ | env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert time.time() - began < 15  # two minutes of waiting, at 60 times
    for said in map(float, r.stdout.split()):
        assert abs(said - (real - DAY + (time.time() - real) * 60)) < 60


def test_the_clock_says_what_it_is_missing(clock: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FASTCLOCK_")} | {"LD_PRELOAD": str(clock)}
    r = subprocess.run([sys.executable, "-c", ""], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 78 and "FASTCLOCK_RATE" in r.stderr


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor(
    "!", lambda ld, tag, node: (tag, ld.construct_sequence(node) if node.value and node.value != "null" else None)
)


def test_it_only_ever_removes_its_own_containers_and_volumes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "the-real-one")
    compose = runpy.run_path(str(SIM / "sim.py"))["COMPOSE"]
    assert compose[:4] == ["docker", "compose", "-p", "ops-os-sim"]


def test_nothing_in_it_can_be_reached_or_reach_out() -> None:
    top = yaml.load((SIM / "compose.yaml").read_text(), _Loader)  # noqa: S506 - a SafeLoader
    assert top["networks"] == {"default": {"internal": True}}
    for ours, theirs in (("hub.yaml", "deploy/docker-compose.hub.yml"), ("home.yaml", "drill/freezer/compose.yaml")):
        changed = yaml.load((SIM / ours).read_text(), _Loader)["services"]  # noqa: S506
        for name, service in yaml.safe_load((ROOT / theirs).read_text())["services"].items():
            assert name in changed, f"{ours} says nothing about {name}, new in {theirs}"
            if not isinstance(changed[name], dict):  # !reset null: not in the simulation
                continue
            for key in ("ports", "extra_hosts"):
                assert key not in service or changed[name][key][0] == "reset", f"{ours} leaves {name}'s {key}"
            assert "env_file" not in service or changed[name]["env_file"][0] == "override", (
                f"{ours} leaves {name} the lake's secrets"
            )
