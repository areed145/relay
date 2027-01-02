"""Two sites that work alone and have no hub between them: each pages for the other when that can't, with real containers.

    python deploy/site/trial_neighbor.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial

It is for a throwaway machine, like ``trial.py``: it needs Docker, the ports of a site (4222, 8096, 8000, 8100), of two links
(7422, 7433), and about 2 GB of memory. The wizard installs one site, ``shed``. The other, ``barn``, is NATS and Relay on
the wizard's files, since a machine has the ports of one. What it makes goes when it is done.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import ops_os
import yaml
from trial import TOOL, link_key, links, must, run, until
from trial_alone import Phone

SAY = """
import asyncio, json, os, sys
from relay.client import Relay
async def main():
    site, event, page = sys.argv[1:]
    async with Relay("dispatch", site=site, servers=["nats://nats:4222"],
                     connect_options={"user": site, "password": os.environ["PASSWORD"]}) as r:
        await r.publish(f"work.page.{event}", json.loads(page))
asyncio.run(main())
"""


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in ("relay", "sigint", "dispatch"):
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    shed, barn, home = top / "shed", top / "barn", top / "machine"
    shed.mkdir()
    barn.mkdir()
    env, tool = {"OPS_OS_HOME": str(home)}, [sys.executable, str(TOOL)]
    os.environ["OPS_OS_HOME"] = str(top / "barns")  # where ``ops_os`` looks for what barn was told, when it makes barn's files
    phones = {"shed": Phone(), "barn": Phone()}
    at_barn = ["docker", "compose", "-f", str(barn / "compose.yaml"), "--env-file", str(barn / "secrets.env")]
    at_shed = ["docker", "compose", "-f", str(home / "shed/compose.yaml"), "--env-file", str(home / "shed/secrets.env")]

    def secret(name: str) -> str:
        return re.search(rf"(?m)^{name}='(.+)'$", (home / "shed/secrets.env").read_text())[1]  # type: ignore[index]

    def page(site: str, tag: str, event: str = "requested") -> None:
        """What the site's Dispatch says when it pages Jo."""
        said = {
            "page_id": tag, "tag": tag, "to": ["jo"], "title": f"{site} {event}", "message": "Low pressure", "about": "case",
            "case_id": tag, "priority": "high", "reason": "new", "quiet": event != "requested", "withdraw": False,
            "final": event == "cleared", "at": ops_os.dt.datetime.now(ops_os.dt.UTC).isoformat(),
        }  # fmt: skip
        word = secret("SITE_NATS_PASSWORD") if site == "shed" else "pb"
        got = run("docker", "run", "--rm", "--network", f"ops-os-{site}_default", "-e", "PASSWORD", "--entrypoint", "python",
                  a.relay, "-c", SAY, site, event, json.dumps(said), env={"PASSWORD": word})  # fmt: skip
        assert got.returncode == 0, got.stderr

    def rang(at: str) -> list[str]:
        return [x["title"] for x in phones[at].pages]

    try:
        gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]

        def bundle(site: str, neighbor: str, people: list[str]) -> dict[str, Any]:
            return {
                "site": site, "size": "alone", "hub": {"site": "lake", "address": f"{gateway}:7499"}, "project": "field",
                "lattice": f"http://{gateway}:8095", "store": "1GB", "historian": "own", "timezone": "America/Chicago",
                "reads": {"opcua": {"address": "opc.tcp://scada.invalid:4840", "under": "nsu=urn:field;s=Wells"}},
                "pager": {"ntfy": f"http://{gateway}:{phones[site].port}"}, "people": {p: f"{p}-{site}" for p in people},
                "neighbors": {neighbor: f"{gateway}:{7433 if neighbor == 'barn' else 7422}"},
                "images": {k: getattr(a, k) for k in ("relay", "nats", "sigint", "dispatch", "influxdb")},
            }  # fmt: skip

        (shed / "bundle.yaml").write_text(yaml.safe_dump(bundle("shed", "barn", ["jo"])))
        got = run(*tool, "up", str(shed), env=env)
        must(got.returncode == 0, "a site that works alone runs, without its hub", got.stdout + got.stderr)
        line = re.search(r"add-neighbor shed --key (\S+) --people jo", got.stdout)
        must(line, "it says what its neighbor needs", got.stdout)
        assert line is not None

        said, seed = bundle("barn", "shed", ["jo"]), link_key.new()
        assert ops_os.faults(said) == []
        ops_os.place("barn").mkdir(parents=True)
        (ops_os.place("barn") / "neighbors.json").write_text(json.dumps([{"site": "shed", "key": line[1]}]))
        leaf = links.leaf("barn", f"{gateway}:7499", "1G", [])
        nats = links.with_neighbors(leaf, "barn", ops_os.near(said), ops_os.lets_in("barn"))
        relay = ops_os.relay_config(said, barn)
        relay["bridges"] = [b for b in relay["bridges"] if b["name"] == "pager"]
        conf = ops_os.compose(said, said["images"], barn)
        conf["services"] = {k: conf["services"][k] for k in ("nats", "relay")}
        conf["services"]["nats"]["ports"] = ["7433:7422"]
        del conf["services"]["relay"]["ports"]
        for name, text in (("nats.conf", nats), ("relay.yaml", yaml.safe_dump(relay)), ("compose.yaml", yaml.safe_dump(conf))):
            (barn / name).write_text(text)
        words = {"RELAY_NATS_PASSWORD": "pa", "SITE_NATS_PASSWORD": "pb", "RELAY_TOKEN": "pc", "INFLUX_TOKEN": "pd",
                 links.seed("shed"): seed, "HUB_LINK_SEED": link_key.new(), "HUB_READINGS_SEED": link_key.new()}  # fmt: skip
        (barn / "secrets.env").write_text("".join(f"{k}='{v}'\n" for k, v in words.items()))
        got = run(*at_barn, "up", "-d", "--wait", "--wait-timeout", "120")
        must(got.returncode == 0, "its neighbor runs, and lets it in", got.stderr)

        def check() -> str:
            return str(run(*tool, "check", str(shed), env=env).stdout)

        until("check says that they are linked", lambda: "barn sends a page for this site" in check(), 60)

        page("shed", "case_1")
        until("a page rings Jo's phone from the site", lambda: rang("shed") == ["shed requested"], 30)
        must(rang("barn") == [], "and not from its neighbor as well")
        phones["shed"].works = False
        page("shed", "case_2")
        until("when the site's own way doesn't work, its neighbor rings Jo", lambda: rang("barn") == ["shed requested"], 30)
        must(phones["barn"].pages[0]["topic"] == "jo-barn", "by the way that the neighbor has for them")
        phones["shed"].works = True
        time.sleep(20)
        must(len(rang("shed")) == 1 and len(rang("barn")) == 1, "and nobody rings Jo a second time")
        page("shed", "case_2", "cleared")
        until("that it is over comes too", lambda: "shed cleared" in rang("shed") + rang("barn"), 30)

        add = [*tool, "add-neighbor", "barn", "--yes", "--people", "jo,kit", "--key"]
        got = run(*add, "nonsense", env=env)
        must(got.returncode and "--key has to be" in got.stderr, "a wrong key is refused", got.stdout + got.stderr)
        got = run(*add, link_key.public(seed), env=env)
        must(got.returncode == 0, "the site lets its neighbor in too", got.stdout + got.stderr)
        must("doesn't know kit" in got.stdout, "and says whom it doesn't know", got.stdout)
        phones["barn"].works = False
        before = len(rang("shed"))
        time.sleep(8)  # a link that was refused is tried again every 5 seconds
        page("barn", "case_3")
        until("then it rings Jo when its neighbor can't", lambda: rang("shed")[before:] == ["barn requested"], 60)
        got = run(*tool, "add-neighbor", "barn", "--remove", "--yes", env=env)
        must(got.returncode == 0 and "no longer" in got.stdout, "it can be stopped", got.stdout + got.stderr)
        ports = run(*at_shed, "ps", "nats", "--format", "{{.Ports}}").stdout
        must("7422->" not in ports, "which closes the port again", ports)
        print("everything passed")
    except (SystemExit, AssertionError):
        for at in (at_shed, at_barn):
            print(run(*at, "logs", "--no-log-prefix", "--tail", "15", "nats", "relay").stdout[-5000:], file=sys.stderr)
        raise
    finally:
        for phone in phones.values():
            phone.srv.shutdown()
        if not os.environ.get("KEEP"):
            for at in (at_shed, at_barn):
                run(*at, "down", "-v", "--timeout", "5")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
