"""Turn a feeder into a site that works alone, beside a test hub, and have it find a problem while the hub is gone.

    python deploy/site/trial_alone.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial --lattice lattice:trial

It is for a throwaway machine, like ``trial.py``: it needs Docker, the ports of a site (4222, 8096, 8000, 8100), of a hub's link
(7422) and of its Lattice (8095), and about 3 GB of memory. What it makes goes when it is done.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml
from trial import TOOL, links, must, run, until

ROOT = Path(__file__).resolve().parents[2]
SAY = """
import asyncio, datetime as dt, json, os, sys
from relay.client import Relay
async def main():
    now = dt.datetime.now(dt.UTC)
    async with Relay("scada", site="shed", servers=["nats://nats:4222"],
                     connect_options={"user": "shed", "password": os.environ["PASSWORD"]}) as r:
        for ago, value in json.loads(sys.argv[1]):
            await r.publish("scada.tag.changed", {"tag": "PUMP.pressure", "value": value, "quality": "good",
                "component": "pressure", "attributes": {"unit_of_measurement": "psi"}}, time=now - dt.timedelta(minutes=ago))
asyncio.run(main())
"""
ASK = """
import os, sys, urllib.request as u
print(u.urlopen(u.Request(sys.argv[1], headers={"Authorization": "Bearer " + os.environ.get(sys.argv[2], "")})).read().decode())
"""


class Phone:
    """Stands in for the server of ntfy: what it is sent is what rings."""

    def __init__(self) -> None:
        pages = self.pages = []  # type: list[dict[str, Any]]
        self.works = True
        phone = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
                said = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if phone.works:
                    pages.append(said)
                self.send_response(200 if phone.works else 503)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args: Any) -> None:
                pass

        self.srv = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


def write_site(site: Path) -> None:
    """A pump, as the pad drill has it, with one limit."""
    pad = ROOT / "drill" / "pad"
    for d in ("lattice", "register", "setup", "sigint"):
        shutil.copytree(pad / d, site / d)
    (site / "register/elements.csv").write_text("element,kind,parent,emptied_by,description\nPUMP,pump,,,The pump\n")
    (site / "register/attributes.csv").write_text("element,attribute,tag,unit\nPUMP,pressure,PUMP.pressure,psi\n")
    setup = yaml.safe_load((site / "setup/dispatch.yaml").read_text())
    steps = setup["processes"]["pad-alarm"]["steps"]
    setup["processes"]["pad-alarm"]["steps"] = [s for s in steps if "agent" not in s]
    (site / "setup/dispatch.yaml").write_text(yaml.safe_dump(setup, sort_keys=False))
    pump = {"entity": "element=shed/PUMP", "id": "shed-pump", "limits": {"pressure": {"low": 20, "on_delay": "2min"}}}
    (site / "sigint/assets.yaml").write_text(yaml.safe_dump({"tag_scheme": "tag", "refresh": "1h", "assets": [pump]}))
    (site / "site.yaml").write_text(yaml.safe_dump({
        "site": "shed", "lattice": {"namespace": "field", "ontology": "lattice/field.yaml", "register": "register"},
        "dispatch": "setup/dispatch.yaml", "sigint": {"assets": "sigint/assets.yaml", "alarms": "sigint/alarms.yaml"},
    }))  # fmt: skip


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in ("relay", "sigint", "dispatch", "lattice"):
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    hub, site, home = top / "hub", top / "sites" / "shed", top / "machine"
    hub.mkdir()
    site.mkdir(parents=True)
    other, second = (links_key() for _ in range(2))
    shutil.copy(links.NATS / "hub.twolinks.conf", hub)
    relay = (links.NATS.parent / "relay.hub.yaml").read_text()
    (hub / "relay.hub.yaml").write_text(re.sub(r"(?m)^  domains:.*$", r"\g<0>\n    scada: {max_age: 30d}", relay, count=1))
    (hub / "dispatch.yaml").write_text(yaml.safe_dump({
        "site": "lake", "store": "sqlite:////var/lib/dispatch/dispatch.db",
        "nats": {"servers": ["nats://nats:4222"], "user": "lake"},
        "relay": {"enabled": True}, "http": {"port": 8100}, "paging": {},
        "lattice": {"url": "http://lattice:8095", "namespace": "field"},
    }))  # fmt: skip
    names = ("RELAY_NATS_PASSWORD", "LAKE_NATS_PASSWORD", "SYS_NATS_PASSWORD", "RELAY_TOKEN", "LAKE_HA_TOKEN", "INFLUX_TOKEN")
    words = "".join(f"{k}=p{k.lower()}\n" for k in names)
    off = "LAKE_HISTORIAN=false\nLAKE_LATTICE=false\n"
    (hub / "hub.env").write_text(f"{words}{off}HEWIE_LINK_KEY={other}\nHEWIE_READINGS_KEY={second}\n")
    (hub / "compose.yaml").write_text(json.dumps({
        "name": "ops-os-trial-hub",
        "services": {
            "nats": {"image": a.nats, "command": ["-c", "/etc/nats/hub.conf"], "env_file": "hub.env", "ports": ["7422:7422"],
                     "volumes": ["./hub.twolinks.conf:/etc/nats/hub.conf:ro", "nats-data:/data"]},
            "relay": {"image": a.relay, "env_file": "hub.env", "depends_on": ["nats"],
                      "environment": {"RELAY_CONFIG": "/etc/relay/relay.yaml"},
                      "volumes": ["./relay.hub.yaml:/etc/relay/relay.yaml:ro"]},
            "lattice": {"image": a.lattice, "ports": ["8095:8095"]},
            "dispatch": {"image": a.dispatch, "depends_on": ["nats"],
                         "environment": {"DISPATCH_NATS_PASSWORD": "plake_nats_password"},
                         "volumes": ["./dispatch.yaml:/etc/dispatch/dispatch.yaml:ro"]},
        },
        "volumes": {"nats-data": {}},
    }))  # fmt: skip
    at_hub = ["docker", "compose", "-f", str(hub / "compose.yaml"), "--env-file", str(hub / "hub.env")]
    at_site = ["docker", "compose", "-f", str(home / "shed/compose.yaml"), "--env-file", str(home / "shed/secrets.env")]
    env, tool = {"OPS_OS_HOME": str(home)}, [sys.executable, str(TOOL)]
    phone = Phone()

    def secret(name: str) -> str:
        return re.search(rf"(?m)^{name}='(.+)'$", (home / "shed/secrets.env").read_text())[1]  # type: ignore[index]

    def say(*values: tuple[float, float]) -> None:
        """Readings that the site's control system gave: how many minutes ago, and the pressure."""
        got = run("docker", "run", "--rm", "--network", "ops-os-shed_default", "-e", "PASSWORD",
                  "--entrypoint", "python", a.relay,
                  "-c", SAY, json.dumps(values), env={"PASSWORD": secret("SITE_NATS_PASSWORD")})  # fmt: skip
        assert got.returncode == 0, got.stderr

    def cases(where: list[str]) -> list[dict[str, Any]]:
        got = run(*where, "exec", "-T", "dispatch", "python", "-c", ASK, "http://127.0.0.1:8100/cases", "DISPATCH_TOKEN")
        return list(json.loads(got.stdout)) if got.returncode == 0 else []

    def stored(subject: str) -> int:
        at = f"http://127.0.0.1:8096/api/messages?subject={subject}&limit=100"
        got = run(*at_hub, "exec", "-T", "relay", "python", "-c", ASK, at, "RELAY_TOKEN")
        return len(re.findall(r'"kind"', got.stdout)) if got.returncode == 0 else -1

    def join(said: str) -> str:
        line = re.search(r"add-site (shed .*)", said)
        must(line, "it says what the hub needs", said)
        assert line is not None
        at = ["--yes", "--compose", str(hub / "compose.yaml"), "--env-file", str(hub / "hub.env")]
        got = run(*tool, "add-site", *line[1].split(), *at)
        must(got.returncode == 0, "and the hub takes it", got.stdout + got.stderr)
        return got.stdout

    try:
        got = run(*at_hub, "up", "-d", "--wait", "--wait-timeout", "180")
        must(got.returncode == 0, "a test hub runs", got.stderr + run(*at_hub, "logs", "--tail", "20").stdout)
        gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]
        lattice = f"http://{gateway}:8095"
        images = {k: getattr(a, k) for k in ("relay", "nats", "sigint", "dispatch", "influxdb")}
        bundle = {
            "site": "shed", "size": "relay", "hub": {"site": "lake", "address": gateway}, "project": "field", "lattice": lattice,
            "reads": {"opcua": {"address": "opc.tcp://scada.invalid:4840", "under": "nsu=urn:field;s=Wells"}}, "store": "1GB",
            "images": {k: images[k] for k in ("relay", "nats")},
        }  # fmt: skip
        (site / "bundle.yaml").write_text(yaml.safe_dump(bundle))
        got = run(*tool, "up", str(site), env=env)
        must(got.returncode == 0, "a feeder runs", got.stdout + got.stderr)
        join(got.stdout)
        say((30, 41))
        until("the hub has its reading", lambda: stored("scada.shed.%3E") == 1)

        write_site(site)
        got = run("docker", "run", "--rm", "--network", "ops-os-trial-hub_default", "-e", "LATTICE_URL=http://lattice:8095",
                  "-v", f"{ROOT}:/relay:ro", "-v", f"{site}:/site:ro", "--user", f"{os.getuid()}", "--entrypoint", "python",
                  a.relay, "/relay/tools/onboard.py", "/site", "--only", "lattice")  # fmt: skip
        must(got.returncode == 0, "the hub's Lattice knows the pump", got.stdout + got.stderr)
        (site / "bundle.yaml").write_text(yaml.safe_dump(bundle | {"images": images}))
        keys = (secret("HUB_LINK_SEED"), secret("HUB_READINGS_SEED"))
        answers = ["2", *[""] * 8, "own", "2", f"http://{gateway}:{phone.port}", "jo", "jo-phone", "", "", "yes", ""]
        got = run(*tool, "setup", str(site), said="\n".join(answers), env=env)
        must(got.returncode == 0, "the wizard makes it a site that works alone", got.stdout + got.stderr)
        must("1 added" in got.stdout or "assets from Lattice: 1" in got.stdout, "with its alarm and its people", got.stdout)
        must(keys == (secret("HUB_LINK_SEED"), secret("HUB_READINGS_SEED")), "and it keeps its keys")
        told = join(got.stdout)
        must("shed: {}" in told, "which says what the hub's Dispatch needs", told)
        must('"work.lake.page.*"' in (hub / "relay.hub.yaml").read_text(), "the hub's pager leaves the site's pages to the site")
        conf = yaml.safe_load((hub / "dispatch.yaml").read_text()) | {"sites": {"shed": {}}}
        (hub / "dispatch.yaml").write_text(yaml.safe_dump(conf))
        run(*at_hub, "restart", "dispatch")

        def check() -> Any:
            return run(*tool, "check", str(site), env=env)

        got = check()
        must(got.returncode == 0 and "linked to lake" in got.stdout, "check finds nothing wrong", got.stdout + got.stderr)
        (site / "bundle.yaml").rename(site / "kept.yaml")
        (site / "bundle.yaml").write_text(yaml.safe_dump(bundle))
        got = run(*tool, "up", str(site), env=env)
        must("Nothing was changed" in got.stderr, "it isn't made a feeder again before the hub takes over", got.stderr)
        (site / "kept.yaml").replace(site / "bundle.yaml")

        run(*at_hub, "stop", "nats", "lattice")
        say(*((m, 40.0) for m in range(20, 8, -1)), *((m, 3.0) for m in range(8, 0, -1)))
        until("with the hub gone, the site opens a case for the low pressure", lambda: len(cases(at_site)) == 1, 240)
        until("and rings Jo", lambda: [x for x in phone.pages if x.get("topic") == "jo-phone"], 60)
        must(cases(at_hub) == [], "the hub knows nothing of it")
        run(*at_hub, "start", "nats", "lattice")
        own = cases(at_site)[0]["id"]
        until("once it is back, the hub shows that case", lambda: [c["id"] for c in cases(at_hub)] == [own])
        until("and has every reading, once", lambda: stored("scada.shed.%3E") == 21)
        until("and the alarm", lambda: stored("sigint.shed.alert.opened") == 1)
        time.sleep(20)
        must(len(cases(at_site)) == len(cases(at_hub)) == 1, "nobody opened a second one")
        must(len(phone.pages) == 1, "and the phone rang once", json.dumps(phone.pages, indent=1))

        run(*at_site, "stop", "sigint")
        got = run(*tool, "check", str(site), env=env)
        must(got.returncode and "sigint isn't running" in got.stdout, "check says when a piece has stopped", got.stdout)
        got = run(*tool, "up", str(site), env=env)
        must(got.returncode == 0 and "1 unchanged" in got.stdout, "up starts it, and that is all", got.stdout + got.stderr)
        theirs = {"url": f"http://{gateway}:{phone.port}", "org": "site", "bucket": "readings"}
        own = {k: v for k, v in images.items() if k != "influxdb"}
        kept = (site / "bundle.yaml").read_text()
        (site / "bundle.yaml").write_text(yaml.safe_dump(yaml.safe_load(kept) | {"historian": theirs, "images": own}))
        got = run(*tool, "up", str(site), env=env)
        must("HISTORIAN_TOKEN" in got.stderr, "another InfluxDB needs a token of its own", got.stdout + got.stderr)
        (site / "bundle.yaml").write_text(kept)
        sealed = home / "shed/secrets.env"
        sealed.write_text(sealed.read_text().replace(secret("INFLUX_TOKEN"), "not-the-token"))
        run(*tool, "up", str(site), env=env)
        got = check()
        must("can't read the site's readings: 401" in got.stdout, "check finds a token that InfluxDB doesn't know", got.stdout)
        print("everything passed")
    except (SystemExit, AssertionError):
        for at in (at_site, at_hub):
            print(run(*at, "logs", "--no-log-prefix", "--tail", "15").stdout[-6000:], file=sys.stderr)
        raise
    finally:
        phone.srv.shutdown()
        if not os.environ.get("KEEP"):
            for at in (at_site, at_hub):
                run(*at, "down", "-v", "--timeout", "5")
            shutil.rmtree(top, ignore_errors=True)
    return 0


def links_key() -> str:
    link_key = __import__("link_key")
    return str(link_key.public(link_key.new()))


if __name__ == "__main__":
    sys.exit(main())
