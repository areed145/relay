"""Install a hub with the wizard, let a second site link in, and have a problem there end up on a phone and answered in Conn.

    python deploy/site/trial_hub.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial --lattice lattice:trial \\
        --helm helm:trial --seer seer:trial --conn conn:trial

It is for a throwaway machine, like ``trial.py``: it needs Docker, a hub's ports (see *Install a site*), and about 4 GB of memory.
What it makes goes when it is done. The second site runs on what the wizard would write for it, but opens no port, since the hub
beside it has them.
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
import urllib.request
from pathlib import Path
from typing import Any

import ops_os
import yaml
from trial import TOOL, links, must, run, until
from trial_alone import ROOT, SAY, Phone, write_site

PIECES = ("relay", "sigint", "dispatch", "lattice", "helm", "seer", "conn")
ONBOARD = ["--entrypoint", "python"]


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in PIECES:
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    a = p.parse_args()
    images = {k: str(getattr(a, k)) for k in (*PIECES, "nats", "influxdb")}
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    mesa, shed, home = top / "sites/mesa", top / "sites/shed", top / "machine"
    mesa.mkdir(parents=True)
    shed.mkdir()
    env, tool, phone = {"OPS_OS_HOME": str(home)}, [sys.executable, str(TOOL)], Phone()
    at_hub = ["docker", "compose", "-f", str(home / "mesa/compose.yaml"), "--env-file", str(home / "mesa/secrets.env")]
    at_shed = ["docker", "compose", "-f", str(top / "shed/compose.yaml"), "--env-file", str(top / "shed/secrets.env")]

    def secret(name: str) -> str:
        return re.search(rf"(?m)^{name}='(.+)'$", (home / "mesa/secrets.env").read_text())[1]  # type: ignore[index]

    def conn(path: str, body: dict[str, Any] | None = None, token: str = "") -> Any:
        """What Jo sees and does, with the word that is Jo's alone."""
        ask = urllib.request.Request(f"http://127.0.0.1:8110{path}", json.dumps(body).encode() if body else None,
                                     {"Authorization": f"Bearer {token or secret('CONN_TOKEN_JO')}",
                                      "Content-Type": "application/json"})  # fmt: skip
        return json.loads(urllib.request.urlopen(ask, timeout=30).read())

    try:
        gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]
        (mesa / "setup").mkdir()
        shutil.copy(ROOT / "drill/pad/hub/dispatch.yaml", mesa / "setup/dispatch.yaml")
        (mesa / "site.yaml").write_text(yaml.safe_dump({"site": "mesa", "dispatch": "setup/dispatch.yaml"}))
        (mesa / "bundle.yaml").write_text(yaml.safe_dump({"images": images}))
        where = f"http://{gateway}:8110"
        ntfy = f"http://{gateway}:{phone.port}"
        answers = ["3", "mesa", "field", "5", "own", "2", ntfy, "jo", "jo-phone", "", where, "", "1", "", "none"]
        before = (mesa / "bundle.yaml").read_text()
        got = run(*tool, "setup", str(mesa), said="\n".join([*answers, "no", ""]), env=env)
        must("Nothing was changed" in got.stderr and not home.exists() and (mesa / "bundle.yaml").read_text() == before,
             "without a yes nothing is changed", got.stdout + got.stderr)  # fmt: skip
        must(all(x in got.stdout for x in ("Conn", "Helm", "Seer", "Lattice", "7422")), "it says what will run", got.stdout)
        got = run(*tool, "setup", str(mesa), said="\n".join([*answers, "yes", ""]), env=env)
        must(got.returncode == 0, "after a yes the hub runs", got.stdout + got.stderr)
        got_up = got.stdout
        must("CONN_TOKEN_JO" in got.stdout and secret("CONN_TOKEN_JO") not in got.stdout, "and says how Jo signs in")
        got = run(*tool, "check", str(mesa), env=env)
        well = got.returncode == 0 and "lets in no other site yet" in got.stdout
        must(well, "check finds nothing wrong", got.stdout + got.stderr)
        rows = conn("/api/panels/health")["rows"]
        print(f"    {json.dumps(rows)[:1500]}")
        must(conn("/api/info")["person"] == "jo", "Jo can sign in to Conn")
        for page in re.findall(rf"{re.escape(where)}(/\S+)", got_up):
            urllib.request.urlopen(f"http://127.0.0.1:8110{page}", timeout=30).read()
        must(len(set(re.findall(rf"{re.escape(where)}/(?:m/|web)", got_up))) == 2, "on the pages that the wizard names", got_up)

        # a second site: a feeder, on the wizard's own files
        seeds = [ops_os.link_key.new() for _ in range(2)]
        keys = [ops_os.link_key.public(x) for x in seeds]
        bundle = {
            "site": "shed", "size": "relay", "hub": {"site": "mesa", "address": gateway}, "project": "field", "store": "1GB",
            "lattice": f"http://{gateway}:8095", "images": {k: images[k] for k in ("relay", "nats")},
            "reads": {"opcua": {"address": "opc.tcp://scada.invalid:4840", "under": "nsu=urn:field;s=Wells"}},
        }  # fmt: skip
        assert ops_os.faults(bundle) == []
        (top / "shed").mkdir()
        nats, relay = links.leaf("shed", f"{gateway}:7422", "1G", []), yaml.safe_dump(ops_os.relay_config(bundle, shed))
        conf = ops_os.compose(bundle, bundle["images"], shed, nats, relay)
        for s in conf["services"].values():
            s.pop("ports")
        for name, text in (("nats.conf", nats), ("relay.yaml", relay), ("compose.yaml", yaml.safe_dump(conf))):
            (top / "shed" / name).write_text(text)
        words = {"RELAY_NATS_PASSWORD": "pa", "SITE_NATS_PASSWORD": "pb", "RELAY_TOKEN": "pc", "HUB_LINK_SEED": seeds[0],
                 "HUB_READINGS_SEED": seeds[1]}  # fmt: skip
        (top / "shed/secrets.env").write_text("".join(f"{k}='{v}'\n" for k, v in words.items()))
        got = run(*at_shed, "up", "-d", "--wait", "--wait-timeout", "120")
        must(got.returncode == 0, "a second site runs", got.stderr)
        add = [*tool, "add-site", "shed", "--key", keys[0], "--readings-key", keys[1], "--yes", "--domains"]
        got = run(*add, "smells", env=env)
        must(got.returncode and "doesn't carry smells" in got.stderr, "the hub refuses what it doesn't carry", got.stderr)
        got = run(*add, "scada", env=env)
        must(got.returncode == 0 and "shed can link in now" in got.stdout, "the hub lets it in", got.stdout + got.stderr)
        got = run(*add, "scada", env=env)
        must("has shed already" in got.stdout, "a second time it says so", got.stdout + got.stderr)
        got = run(*tool, "up", str(mesa), env=env)
        must(got.returncode == 0 and '"*.shed.*.*"' in (home / "mesa/nats.conf").read_text(), "and it stays let in after an up")

        write_site(shed)
        mine = yaml.safe_load((shed / "setup/dispatch.yaml").read_text())
        mine = {k: v for k, v in mine.items() if k not in ("roles", "on_call", "paging")}  # the hub's setup has who is on call
        (shed / "setup/dispatch.yaml").write_text(yaml.safe_dump(mine, sort_keys=False))
        tokens = {"LATTICE": "LATTICE_TOKEN", "DISPATCH": "DISPATCH_SETUP_TOKEN", "SIGINT": "SIGINT_API_KEY",
                  "RELAY": "RELAY_TOKEN"}  # fmt: skip
        ports = {"LATTICE": 8095, "DISPATCH": 8100, "SIGINT": 8000, "RELAY": 8096}
        given = {f"{k}_URL": f"http://{k.lower()}:{n}" for k, n in ports.items()}
        given |= {f"ONBOARD_{k}_TOKEN": secret(v) for k, v in tokens.items()}
        got = run("docker", "run", "--rm", "--network", "ops-os-mesa_default", *(x for k in given for x in ("-e", k)),
                  "-v", f"{ROOT}:/relay:ro", "-v", f"{shed}:/site:ro", "--user", f"{os.getuid()}", *ONBOARD,
                  a.relay, "/relay/tools/onboard.py", "/site", env=given)  # fmt: skip
        must(got.returncode == 0, "the hub's pieces take the second site's setup", got.stdout + got.stderr)
        readings = [*((m, 40.0) for m in range(20, 8, -1)), *((m, 3.0) for m in range(8, 0, -1))]
        got = run("docker", "run", "--rm", "--network", "ops-os-shed_default", "-e", "PASSWORD", *ONBOARD,
                  a.relay, "-c", SAY, json.dumps(readings), env={"PASSWORD": "pb"})  # fmt: skip
        must(got.returncode == 0, "its pump loses pressure", got.stderr)

        def rung() -> list[dict[str, Any]]:
            return [x for x in phone.pages if x.get("topic") == "jo-phone" and f"{where}/m/" in json.dumps(x)]

        until("which rings Jo, with a link into Conn", rung, 240)
        case = re.search(r"#/case/([\w-]+)", json.dumps(rung()[0]))
        must(case, "to the case", json.dumps(rung()[0]))
        assert case
        got = conn("/api/act", {"action": "accept_case", "target": case[1], "viewer": "jo"})
        said = json.dumps(conn(f"/api/case/{case[1]}"))
        must('"jo"' in said and "shed" in said, "Jo accepts it there", json.dumps(got) + said[:3000])
        errors = {x["name"]: x["error"] for x in conn("/api/overview") if x.get("error")}
        must(not errors, "every panel of Conn has its answer", json.dumps(errors))
        time.sleep(5)
        must(len(rung()) == 1, "and the phone rang once", json.dumps(phone.pages, indent=1))
        print("everything passed")
    except (SystemExit, AssertionError, OSError):
        for at in (at_shed, at_hub):
            print(run(*at, "logs", "--tail", "15").stdout[-16000:], file=sys.stderr)
        raise
    finally:
        phone.srv.shutdown()
        if not os.environ.get("KEEP"):
            for at in (at_shed, at_hub):
                run(*at, "down", "-v", "--timeout", "3")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
