"""Back up a made-up hub, destroy it, and put it back from its backup, while a house beside it goes on sending alarms.

    python deploy/site/trial_rebuild.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial \\
        --lattice lattice:trial --helm helm:trial

It is for a throwaway machine, like ``trial.py``: it needs Docker, the port of a hub's link (7422), and about 3 GB of memory.
What it makes goes when it is done.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from trial import HERE, must, run, until
from trial_alone import Phone

ROOT = HERE.parents[1]
TOOL = [sys.executable, str(HERE / "backup.py")]
CALL = """
import json, os, sys, urllib.error, urllib.request as u
url, body = sys.argv[1], sys.argv[2]
head = {"Content-Type": "application/json", "X-API-Key": os.environ.get("SIGINT_API_KEY", "")}
try:
    print(u.urlopen(u.Request(url, body.encode() if body else None, head, method=sys.argv[3]), timeout=30).read().decode())
except urllib.error.HTTPError as e:
    print(json.dumps({"refused": e.code, "why": e.read().decode()}))
"""
ALERT = """
import asyncio, json, os, sys
from relay.client import Relay
async def main():
    async with Relay("sigint", site="hewie", servers=["nats://nats:4222"],
                     connect_options={"user": "hewie", "password": os.environ["HEWIE_NATS_PASSWORD"]}) as r:
        name = sys.argv[1]
        await r.publish("sigint.alert.opened", {"alert_id": name, "summary": name, "class": "alarm", "record": name,
            "monitor": "limits:temperature", "severity": "major", "priority": "high"}, entities=["ent_" + name.replace(" ", "_")])
asyncio.run(main())
"""
FLUX = """
import json, os, sys, urllib.request as u
def ask(path, body, kind):
    head = {"Authorization": "Token " + os.environ["SIGINT_INFLUX_TOKEN"], "Content-Type": kind}
    return u.urlopen(u.Request("http://influxdb:8086/api/v2/" + path, body.encode(), head), timeout=30).read().decode()
if sys.argv[1] == "write":
    ask("write?org=home&bucket=readings", "pump pressure=41", "text/plain")
flux = {"query": 'from(bucket:"readings") |> range(start:-1d)', "type": "flux"}
print(ask("query?org=home", json.dumps(flux), "application/json"))
"""
NATS = {"servers": ["nats://nats:4222"]}


def stack(top: Path, a: argparse.Namespace, phone: int) -> dict[str, list[str]]:
    """The two sites as Compose projects: the hub with every store it can have, and the house with NATS and Relay."""
    domains = {d: {"max_age": "30d"} for d in ("sigint", "work", "control", "lattice")}
    relay = {
        "deployment": "home", "namespace": "home", "service": "relay", "nats": NATS | {"user": "relay"},
        "store": "sqlite:////var/lib/relay/relay.db", "registry": {"mode": "strict", "paths": ["/etc/relay/kinds"]},
        "http": {"port": 8096},
    }  # fmt: skip
    top_hub = {"role": "hub", "sites": ["lake", "hewie"], "domains": domains, "site_buffer": {"max_age": "14d"}}
    pager = {"name": "pager", "type": "notify", "channels": {"ntfy": {"type": "ntfy", "url": f"http://host.docker.internal:{phone}"}},
             "people": {"adam": {"ntfy": "adam-phone"}}, "routes": [{"match": "work.lake.page.*", "page": True}]}  # fmt: skip
    dispatch = {
        "site": "lake", "store": "sqlite:////var/lib/dispatch/dispatch.db", "nats": NATS | {"user": "lake"},
        "relay": {"enabled": True}, "http": {"port": 8100}, "roles": {"adam": ["on-call"]},
        "processes": {"alarm": {"close_on": ["cleared"], "steps": [{"name": "look", "title": "Go and look", "role": "on-call"}]}},
        "triggers": [{"name": "alarms", "open": "sigint.*.alert.opened", "close": "sigint.*.alert.closed", "process": "alarm",
                      "key": ["data.alert_id"], "feedback": "data.alert_id", "title": "{data[summary]}",
                      "priority": {"field": "data.priority", "map": {"high": "high"}}}],
        "paging": {"batch": "1s", "settle": "2s",
                   "escalation": {"on-call": [{"to": "on-call"}, {"to": "on-call", "after": "40s"}]}},
    }  # fmt: skip
    helm = {
        "site": "lake", "nats": NATS | {"user": "lake"}, "relay": {"enabled": True}, "http": {"port": 8102},
        "roles": {"adam": ["owners"]}, "adapters": {"house": {"type": "log"}},
        "routes": [{"match": {"action": "*"}, "adapter": "house"}],
        "policies": [{"name": "valves", "match": {"action": "valve.*"}, "approvals": 1, "approvers": ["owners"], "expires": "4h"},
                     {"name": "lights", "match": {"action": "light.*"}}],
    }  # fmt: skip
    kinds = ROOT / "examples/kinds"
    files: dict[str, dict[str, Any]] = {
        "hub": {"relay.yaml": relay | {"site": "lake", "topology": top_hub, "bridges": [pager]},
                "dispatch.yaml": dispatch, "helm.yaml": helm},
        "house": {"relay.yaml": relay | {"site": "hewie", "topology": {**top_hub, "role": "leaf", "hub_site": "lake"}}},
    }  # fmt: skip
    for site, each in files.items():
        (top / site).mkdir()
        for name, conf in each.items():
            (top / site / name).write_text(json.dumps(conf))
        shutil.copytree(kinds, top / site / "kinds")
    shutil.copy(ROOT / "deploy/nats/hub.conf", top / "hub")
    shutil.copy(ROOT / "deploy/nats/leaf.conf", top / "house")
    (top / "hub/hub.env").write_text("".join(f"{k}=p-{k.lower()}$1\n" for k in (
        "RELAY_NATS_PASSWORD", "LAKE_NATS_PASSWORD", "SYS_NATS_PASSWORD", "INFLUX_TOKEN", "SIGINT_API_KEY")
    ).replace("$1", "-1") + "LEAF_NATS_PASSWORD=pleaf\n")  # fmt: skip
    (top / "house/house.env").write_text("RELAY_NATS_PASSWORD=prelay\nHEWIE_NATS_PASSWORD=phewie\n"
                                         "HUB_LEAF_URL=nats-leaf://leaf:pleaf@host.docker.internal:7422\n")  # fmt: skip
    out = {"host.docker.internal": "host-gateway"}
    relay_of = {"image": a.relay, "environment": {"RELAY_CONFIG": "/etc/relay/relay.yaml"}, "depends_on": ["nats"],
                "extra_hosts": out,
                "volumes": ["./relay.yaml:/etc/relay/relay.yaml:ro", "./kinds:/etc/relay/kinds:ro", "relay-data:/var/lib/relay"],
                "restart": "unless-stopped"}  # fmt: skip
    after = {"relay": {"condition": "service_healthy"}}  # which makes the streams that the others listen to (#815)
    hub = {
        "nats": {"image": a.nats, "command": ["-c", "/etc/nats/hub.conf"], "env_file": "hub.env", "ports": ["7422:7422"],
                 "volumes": ["./hub.conf:/etc/nats/hub.conf:ro", "nats-data:/data"], "restart": "unless-stopped"},
        "relay": relay_of | {"env_file": "hub.env"},
        "lattice": {"image": a.lattice, "volumes": ["lattice-data:/var/lib/lattice"], "restart": "unless-stopped"},
        "influxdb": {"image": a.influxdb, "volumes": ["influx-data:/var/lib/influxdb2"], "restart": "unless-stopped",
                     "healthcheck": {"test": ["CMD", "influx", "ping"], "interval": "3s", "retries": 40},
                     "environment": {
                         "DOCKER_INFLUXDB_INIT_MODE": "setup", "DOCKER_INFLUXDB_INIT_USERNAME": "admin",
                         "DOCKER_INFLUXDB_INIT_PASSWORD": "${INFLUX_TOKEN:?}", "DOCKER_INFLUXDB_INIT_ORG": "home",
                         "DOCKER_INFLUXDB_INIT_BUCKET": "readings", "DOCKER_INFLUXDB_INIT_ADMIN_TOKEN": "${INFLUX_TOKEN:?}"}},
        "sigint": {"image": a.sigint, "volumes": ["sigint-data:/data"], "restart": "unless-stopped", "depends_on": after,
                   "command": ["sigint", "serve", "--host", "0.0.0.0", "--port", "8000", "--every", "5min",
                               "--source", "influx+http://influxdb:8086?org=home&bucket=readings"],
                   "environment": {"SIGINT_INFLUX_TOKEN": "${INFLUX_TOKEN:?}", "SIGINT_API_KEY": "${SIGINT_API_KEY:?}",
                                   "LATTICE_URL": "http://lattice:8095", "SIGINT_NATS_USER": "lake",
                                   "SIGINT_NATS_PASSWORD": "${LAKE_NATS_PASSWORD:?}",
                                   "SIGINT_SINKS": "relay+nats://nats:4222?site=lake"}},
        "dispatch": {"image": a.dispatch, "environment": {"DISPATCH_NATS_PASSWORD": "${LAKE_NATS_PASSWORD:?}"},
                     "volumes": ["./dispatch.yaml:/etc/dispatch/dispatch.yaml:ro", "dispatch-data:/var/lib/dispatch"],
                     "depends_on": after, "restart": "unless-stopped"},
        "helm": {"image": a.helm, "environment": {"HELM_NATS_PASSWORD": "${LAKE_NATS_PASSWORD:?}"},
                 "volumes": ["./helm.yaml:/etc/helm/helm.yaml:ro", "helm-data:/var/lib/helm"],
                 "depends_on": after, "restart": "unless-stopped"},
    }  # fmt: skip
    house = {
        "nats": {"image": a.nats, "command": ["-c", "/etc/nats/leaf.conf"], "env_file": "house.env", "extra_hosts": out,
                 "volumes": ["./leaf.conf:/etc/nats/leaf.conf:ro", "nats-data:/data"]},
        "relay": relay_of | {"env_file": "house.env"},
    }  # fmt: skip
    at = {}
    for site, services in (("hub", hub), ("house", house)):
        names = {v.partition(":")[0] for s in services.values() for v in s["volumes"] if not v.startswith(".")}
        conf = {"name": f"ops-os-trial-{site}", "services": services, "volumes": {v: {} for v in names}}
        (top / site / "compose.yaml").write_text(json.dumps(conf))
        at[site] = ["docker", "compose", "-f", str(top / site / "compose.yaml"), "--env-file", str(top / site / f"{site}.env")]
    return at


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in ("relay", "sigint", "dispatch", "lattice", "helm"):
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    nas, machine, away = top / "nas", top / "machine", top / "away"
    nas.mkdir()
    phone = Phone()
    at = stack(top, a, phone.port)
    env = {"OPS_OS_HOME": str(machine)}
    hub = ["docker", "compose", "-p", "ops-os-trial-hub"]
    ports = {"dispatch": 8100, "helm": 8102, "sigint": 8000, "relay": 8096}

    def ask(piece: str, path: str, body: Any = None, how: str = "") -> Any:
        got = run(*hub, "exec", "-T", piece, "python", "-c", CALL, f"http://127.0.0.1:{ports[piece]}{path}",
                  "" if body is None else json.dumps(body), how or ("GET" if body is None else "POST"))  # fmt: skip
        return json.loads(got.stdout) if got.returncode == 0 else []

    def alarm(name: str) -> None:
        """An alarm at the house, which the hub's Dispatch opens a case for."""
        got = run(*at["house"], "exec", "-T", "relay", "python", "-c", ALERT, name)
        assert got.returncode == 0, got.stderr

    def cases(state: str = "open") -> dict[str, str]:
        return {c["title"]: c["id"] for c in ask("dispatch", f"/cases?state={state}")}

    def rung(name: str) -> int:
        return sum(name in json.dumps(x) for x in phone.pages)

    def changed() -> bool:
        return '"low": 23' in json.dumps(ask("sigint", "/ops/setups/lake"))

    def answer(name: str) -> None:
        """Adam goes and looks, and that is that."""
        [task] = [t for t in ask("dispatch", f"/cases/{cases()[name]}")["tasks"] if t["state"] in ("ready", "claimed")]
        got = ask("dispatch", f"/tasks/{task['id']}/complete", {"by": "adam", "result": {}, "close_anyway": "It is off"})
        assert "refused" not in got, got

    for x in at.values():  # what an earlier run may have left
        run(*x, "down", "-v", "--timeout", "2")
    try:
        for site in ("hub", "house"):
            got = run(*at[site], "up", "-d", "--wait", "--wait-timeout", "240")
            must(got.returncode == 0, f"the {site} runs", got.stderr + run(*at[site], "logs", "--tail", "20").stdout)
        for name in ("Freezer warm", "Sump high", "Gate open"):
            alarm(name)
        until("the hub has a case for each of the house's alarms", lambda: len(cases()) == 3)
        until("and paged Adam", lambda: phone.pages)
        ask("dispatch", "/shelved", {"alarm": "Gate open", "by": "adam", "reason": "It is being painted",
                                     "until": (dt.datetime.now(dt.UTC) + dt.timedelta(hours=4)).isoformat()})  # fmt: skip
        [shelved] = ask("dispatch", "/shelved")
        pump = {"namespace": "home", "assets": [{"entity": "element=lake/PUMP", "id": "pump",
                                                 "limits": {"pressure": {"low": 23}}}],
                "records": [{"id": "pump-low", "match": {"asset": "pump"}, "summary": "The pump stopped"}]}  # fmt: skip
        got = ask("sigint", "/ops/setups/lake?by=adam", pump, "PUT")
        must(changed(), "an alarm is changed", json.dumps(got))
        ask("helm", "/commands", {"target": "ent_MAIN", "action": "valve.close", "requested_by": "kate", "reason": "A leak"})
        [waits] = ask("helm", "/commands?state=pending")
        got = run(*hub, "exec", "-T", "sigint", "python", "-c", FLUX, "write")
        must("pressure" in got.stdout, "a command waits for approval, and there is a reading", got.stderr)

        got = run(*TOOL, "key", env=env)
        key = re.search(r"ops-os-backup-\S+", got.stdout)
        must(key, "the key of its backups is made", got.stdout + got.stderr)
        assert key
        away.write_text(key[0])
        got = run(*TOOL, "make", "--project", "ops-os-trial-hub", "--to", str(nas), env=env)
        must(got.returncode == 0, "a backup is made", got.stdout + got.stderr)
        print("    " + got.stdout.strip().replace("\n", "\n    "))
        [backup] = nas.glob("*.backup")
        raw = backup.read_bytes()
        must(not any(x in raw for x in (b"p-relay", b"p-influx", b"Freezer", b"valve.close")), "no secret or name can be read")
        must(len(cases()) == 3, "the hub goes on")

        answer("Sump high")
        alarm("Smoke")
        until("another alarm comes after the backup", lambda: "Smoke" in cases())
        until("which pages Adam too", lambda: rung("Smoke"))
        answer("Smoke")
        must(set(cases()) == {"Freezer warm", "Gate open"}, "Adam answers that one, and one from before the backup")
        stopped = dt.datetime.now(dt.UTC)
        must(run(*at["hub"], "down", "-v", "--timeout", "2").returncode == 0, "the hub is destroyed")
        shutil.rmtree(top / "hub")
        shutil.rmtree(machine)
        time.sleep(3)
        alarm("Leak")
        before = len(phone.pages)

        back = [*TOOL, "restore", str(backup), "--key-file", str(away), "--stopped", stopped.isoformat(), "--by", "adam", "--yes"]
        wrong = top / "wrong"
        wrong.write_text(re.search(r"ops-os-backup-\S+", run(*TOOL, "key", env={"OPS_OS_HOME": str(top / "x")}).stdout)[0])  # type: ignore[index]
        got = run(*[str(wrong) if x == str(away) else x for x in back], env=env)
        must(got.returncode and "isn't the one of this backup" in got.stderr, "another key doesn't open it", got.stderr)
        got = run(*back, env=env)
        must(got.returncode == 0, "it is put back from its backup", got.stdout + got.stderr)
        print("    " + got.stdout.strip().replace("\n", "\n    "))
        must("Sump high" in got.stdout and "valve.close" in got.stdout, "and says which cases and commands to look at")
        got = run(*back, env=env)
        must(got.returncode and "isn't empty" in got.stderr, "it doesn't go over what is there", got.stderr)

        until("the alarm that came while it was gone opens its case", lambda: "Leak" in cases())
        until("and pages", lambda: rung("Leak"), 60)
        must(set(cases()) >= {"Freezer warm", "Sump high", "Gate open", "Smoke"}, "the cases are there", str(cases()))
        must([s["id"] for s in ask("dispatch", "/shelved")] == [shelved["id"]], "the shelved alarm is still shelved")
        must(changed(), "the changed alarm is as it was changed")
        got = run(*hub, "exec", "-T", "sigint", "python", "-c", FLUX, "read")
        must("pressure" in got.stdout, "the reading is there", got.stdout + got.stderr)
        events = ask("relay", "/api/messages?subject=sigint.hewie.%3E&limit=100")
        found = {n: json.dumps(events).count(f'"summary": "{n}"') for n in ("Freezer warm", "Smoke", "Leak")}
        must(set(found.values()) == {1}, "each of the house's alarms is there once", str(found))
        now = ask("helm", "/commands?state=pending")
        must([c["id"] for c in now] == [waits["id"]], "the command still waits")
        got = ask("helm", f"/commands/{waits['id']}/approve", {"by": "adam"})
        must("on hold by adam" in json.dumps(got), "and can't be approved before the hold is lifted", json.dumps(got))
        got = ask("helm", "/commands", {"target": "ent_LAMP", "action": "light.turn_on", "requested_by": "kate"})
        must(got["state"] == "blocked", "nor does one run that needs no approval", json.dumps(got))
        [hold] = ask("helm", "/holds")
        ask("helm", f"/holds/{hold['id']}/lift", {"by": "adam", "reason": "I looked"})
        time.sleep(60)  # longer than the next level of a page
        must([c["id"] for c in ask("helm", "/commands?state=pending")] == [waits["id"]], "lifting the hold runs nothing")
        got = ask("helm", f"/commands/{waits['id']}/approve", {"by": "adam"})
        must(got["state"] == "succeeded", "and the command runs once it is approved", json.dumps(got))
        new = [x for x in phone.pages[before:] if "Leak" not in json.dumps(x)]
        must(not new, "nobody was paged again for what came before", json.dumps(new, indent=1))
        got = run(*TOOL, "make", "--project", "ops-os-trial-hub", "--to", str(nas), "--keep", "1", env=env)
        one = len(list(nas.glob("*.backup"))) == 1
        must(got.returncode == 0 and one, "and it can be backed up again", got.stdout + got.stderr)
        print("everything passed")
    except (SystemExit, AssertionError, KeyError, ValueError):
        for x in (hub, at["house"]):
            print(run(*x, "logs", "--no-log-prefix", "--tail", "25").stdout[-9000:], file=sys.stderr)
        raise
    finally:
        phone.srv.shutdown()
        if not os.environ.get("KEEP"):
            for x in (hub, at["house"]):
                run(*x, "down", "-v", "--timeout", "2")
            run("docker", "run", "--rm", "--user", "0", "-v", f"{top}:/t", "--entrypoint", "sh", a.relay, "-c", "rm -rf /t/*")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
