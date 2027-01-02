"""Let a site in with a code at a hub that was set up by hand, from a checkout, as the lake is (#887).

    python deploy/site/trial_by_hand.py --relay relay:trial

It is for a throwaway machine, like ``trial_join.py``, whose new machine it uses. The hub is ``docker-compose.hub.yml`` in a
checkout that an update replaces, behind a script around compose. Another house links in to it from before, and has to be there
after each step: with the folder, with a new site in it, after an update of the checkout, and back on the checkout's own files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
from pathlib import Path
from typing import Any

import joining
import yaml
from trial import must, run, until
from trial_alone import ROOT
from trial_join import MACHINE, NET, Machine, Terminal, said_line, serve

NAME = "ops-os-trial-hand"
link_key = __import__("link_key")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--relay", required=True, help="the image of Relay to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--machine", help="an image made before from machine.Dockerfile, where that can't be built")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    relay, folder, web = top / "relay", top / "sites", top / "web"
    checkout = ["git", "-C", str(relay), "-c", "user.name=trial", "-c", "user.email=trial@example.com"]
    gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]
    (web / "latest/download").mkdir(parents=True)
    folder.mkdir()
    for part in ("deploy", "examples/kinds", "tools", "drill/freezer"):
        shutil.copytree(ROOT / part, relay / part, ignore=shutil.ignore_patterns("__pycache__", "*.env"))
    (relay / ".gitignore").write_text("hub.env\n__pycache__\n")
    shutil.copy(ROOT / "deploy/site/join.sh", web / "latest/download/join.sh")
    with tarfile.open(web / "relay.tar.gz", "w:gz") as tar:
        tar.add(relay, "relay-trial", filter=lambda i: None if "__pycache__" in i.name else i)
    port, seed = serve(web), link_key.new()
    os.environ.update(OPS_OS_HOME=str(top / "machine"), OPS_OS_RELEASES=f"http://{gateway}:{port}")
    words = {k: f"p{k.lower()}" for k in ("RELAY_NATS_PASSWORD", "LAKE_NATS_PASSWORD", "SYS_NATS_PASSWORD", "RELAY_TOKEN",
                                          "LAKE_HA_TOKEN", "INFLUX_TOKEN")}  # fmt: skip
    words |= {"HUB_CONF": "hub.sitekeys.conf", "NATS_TAG": a.nats.partition(":")[2], "HEWIE_LINK_KEY": link_key.public(seed),
              "LAKE_HISTORIAN": "false", "LAKE_LATTICE": "false"}  # fmt: skip
    (relay / "deploy/hub.env").write_text("".join(f"{k}={v}\n" for k, v in words.items()))
    mine = top / "hub"  # as the lake has one
    mine.write_text(f"#!/bin/sh\nexec docker compose -p {NAME} -f {relay}/deploy/docker-compose.hub.yml "
                    f'--env-file {relay}/deploy/hub.env "$@"\n')  # fmt: skip
    mine.chmod(0o755)
    tool = [sys.executable, str(relay / "deploy/site/ops_os.py")]
    keeper: subprocess.Popen[bytes] | None = None

    def asks(path: str) -> Any:
        try:
            return joining.call(8096, words["RELAY_TOKEN"], path)
        except (urllib.error.HTTPError, OSError):
            return None

    def inside(service: str, file: str) -> str:
        return run(str(mine), "exec", "-T", service, "cat", file).stdout

    def started(service: str) -> str:
        return run(str(mine), "ps", "-q", service).stdout.strip()

    def linked() -> int:
        got = run(str(mine), "exec", "-T", "nats", "wget", "-qO-", "http://127.0.0.1:8222/leafz")
        return int(json.loads(got.stdout)["leafnodes"]) if got.returncode == 0 else 0

    def says(own: dict[str, Any]) -> None:
        (folder / "hub.yaml").write_text(yaml.safe_dump({"compose": [str(mine)]} | own))

    def ups(what: str) -> str:
        got = run(*tool, "up", str(folder))
        must(got.returncode == 0, what, got.stdout + got.stderr)
        until("  and the other house is linked", lambda: linked() >= 1)
        return got.stdout

    try:
        run("docker", "tag", a.relay, f"{NAME}-relay")  # as the lake builds it
        for step in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "as it is"]):
            must(run(*checkout, *step).returncode == 0, f"git {step[0]}")
        got = run(str(mine), "up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "nats", "relay")
        must(got.returncode == 0, "a hub that somebody set up from a checkout", got.stderr)
        got = run("docker", "run", "-d", "--name", f"{NAME}-hewie", "-e", f"HUB_LEAF_URL=nats-leaf://{gateway}:7422",
                  "-e", f"HUB_LINK_SEED={seed}", "-e", "RELAY_NATS_PASSWORD=px", "-e", "HEWIE_NATS_PASSWORD=py",
                  "-v", f"{relay}/deploy/nats/leaf.sitekeys.conf:/etc/nats/leaf.conf:ro", a.nats,
                  "-c", "/etc/nats/leaf.conf")  # fmt: skip
        must(got.returncode == 0, "another house", got.stderr)
        until("  which links in", lambda: linked() == 1)
        nats, conf = inside("nats", "/etc/nats/hub.conf"), inside("relay", "/etc/relay/relay.yaml")

        says({})
        ups("it runs on the folder's files")
        same = (inside("nats", "/etc/nats/hub.conf"), inside("relay", "/etc/relay/relay.yaml")) == (nats, conf)
        must(same, "without a site and joins they are the checkout's own, to the letter")
        was = started("nats"), started("relay")
        ups("a second time")
        must((started("nats"), started("relay")) == was, "nothing starts again")
        must(run("curl", "-s", "--noproxy", "*", f"http://{gateway}:8097/").returncode != 0, "and no new site can ask")

        says({"joins": {"address": gateway, "people": ["jo"]}})
        out = ups("with joins it takes new sites")
        must(started("nats") == was[0], "NATS went on")
        if "only while this runs" in out:
            keeper = subprocess.Popen([*tool, "let-in", str(folder)])
        make = (["tag", a.machine, MACHINE] if a.machine else
                ["build", "-q", "-t", MACHINE, "-f", f"{ROOT}/deploy/site/machine.Dockerfile", str(web)])  # fmt: skip
        got = run("docker", *make)
        must(got.returncode == 0, "the new machine's image", got.stderr)
        jo = Terminal(*tool, "new-site", str(folder), "barn")
        line = said_line(jo)
        barn = Machine("barn", {"relay": a.relay, "nats": a.nats})
        t = barn.installs(line, f"OPS_OS_SOURCE=http://{gateway}:{port}/relay.tar.gz")
        must(t.sees("It shows", 180), "barn asks to join", t.out)
        jo.asked("barn wants to join[\\s\\S]*Type yes", "yes")
        must(t.sees("barn is in, and linked to lake", 180), "the hub lets it in, and it links", t.out)
        must(jo.sees("barn is in"), "the hub says so too", jo.out)
        until("the other house is still there", lambda: linked() == 3)  # barn has two

        def heard(n: int) -> None:
            say = f"""import sys, re; sys.path.insert(0, "/root/ops-os/.installer/deploy/site"); import trial
trial.report(re.search(r"DEVICES_PASSWORD='(.+)'", open("/root/.ops-os/barn/secrets.env").read())[1], {n})"""
            got = barn.run(*barn.python, "-c", say)
            must(got.returncode == 0, "a device at barn says something", got.stderr)
            until("  and the hub has it", lambda: f'"n": {n}' in json.dumps(asks("/api/messages?subject=z2m.barn.*.*")))

        heard(7)
        dirty = run(*checkout, "status", "--porcelain").stdout
        must(not dirty, "the checkout has no edits, so updates go on", dirty)

        file = relay / "deploy/relay.hub.yaml"
        file.write_text(file.read_text().replace("consoles: 5 ", "consoles: 6 "))
        run(*checkout, "commit", "-qam", "an update")
        update = ["up", "-d", "--wait", "--no-build", "--no-deps", "--force-recreate", "relay"]
        got = run(str(folder / "compose"), *update)
        now = inside("relay", "/etc/relay/relay.yaml")
        must(got.returncode == 0 and "consoles: 6 " in now, "an update of the checkout is what Relay runs on", got.stderr)
        must("barn" in yaml.safe_load(now)["topology"]["sites"], "  with barn in it still")
        until("  and it is back", lambda: asks("/api/joins") is not None)
        heard(8)
        got = run(*tool, "check", str(folder))
        must(got.returncode == 0 and "lets in barn" in got.stdout, "check says so", got.stdout + got.stderr)
        got = run(*tool, "add-site", "pad", "--key", link_key.public(seed), "--readings-key", link_key.public(seed), "--domains",
                  "z2m", "--yes", "--compose", str(relay / "deploy/docker-compose.hub.yml"),
                  "--env-file", str(relay / "deploy/hub.env"), env={"COMPOSE_PROJECT_NAME": NAME})  # fmt: skip
        must(got.returncode and "--folder" in got.stderr, "add-site leaves the checkout alone", got.stdout + got.stderr)

        good = file.read_text()
        file.write_text(re.sub(r"(?m)^  sites: .*$", "  sites:\n    - lake", good))  # as an update could do
        was = started("nats"), started("relay")
        got = run(str(folder / "compose"), *update)
        must(got.returncode and "topology.sites" in got.stderr, "an update that can't have barn in it stops", got.stderr)
        must((started("nats"), started("relay")) == was and linked() == 3, "  and the hub goes on as it was")
        file.write_text(good)

        says({})
        ups("without joins, it takes no new sites")
        must(run("curl", "-s", "--noproxy", "*", f"http://{gateway}:8097/").returncode != 0, "  and the port is closed")
        got = run(str(mine), "up", "-d", "--wait", "--no-build", "--no-deps", "--force-recreate", "nats", "relay")
        back = got.returncode == 0 and inside("nats", "/etc/nats/hub.conf") == nats
        must(back, "the way back is the hub's own compose", got.stderr)
        time.sleep(8)
        must(linked() == 1, "the other house is linked, and barn is out", str(linked()))
        print("everything passed")
    except (SystemExit, AssertionError, OSError, KeyError):
        print(run(str(mine), "logs", "--tail", "15", "relay", "nats").stdout[-9000:], file=sys.stderr)
        raise
    finally:
        if keeper:
            keeper.terminate()
        if not os.environ.get("KEEP"):
            joining.keep_running("lake", Path(tool[1]), folder, top / "machine", wanted=False)
            run("docker", "rm", "-fv", f"{NAME}-hewie", f"{NET}-barn")
            run(str(mine), "down", "-v", "--timeout", "3")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
