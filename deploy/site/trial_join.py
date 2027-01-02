"""Add sites with the one line: to a hub from the wizard, from machines of their own, with a yes, a no and a wrong code (#874).

    python deploy/site/trial_join.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial \\
        --lattice lattice:trial --helm helm:trial --seer seer:trial --conn conn:trial [--tailscale]

It is for a throwaway machine, like ``trial_hub.py``. Each new machine is a container with a Docker of its own, where the
line runs at a terminal. At the hub a person runs ``new-site``, which gives it and takes the yes. With ``--tailscale``
one more can't reach the hub until it is on a tailnet, which a Headscale here keeps, so no account is needed.

With ``--installers`` it tries what those machines have already (#888): one that has only systemd and a person who isn't
root gets Docker, uv and Tailscale from their own installers, and systemd here runs ``let-in``. It needs the internet, and
systemd and uv on this machine. What nothing tries is signing in on Tailscale's own page.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import joining
import yaml
from trial import TOOL, links, must, run, until
from trial_alone import ROOT, Phone

PIECES = ("relay", "sigint", "dispatch", "lattice", "helm", "seer", "conn")
MACHINE = "ops-os-machine:trial"
NET = "ops-os-trial-join"
BARE = f"{NET}-bare"


class Terminal:
    """A person at a machine: reads what it asks, and answers."""

    def __init__(self, *args: str) -> None:
        self.out, self.at = "", 0
        ours, theirs = pty.openpty()
        self.proc = subprocess.Popen(args, stdin=theirs, stdout=theirs, stderr=theirs, start_new_session=True)
        os.close(theirs)
        self.tty = ours

    def sees(self, what: str, wait: float = 60) -> bool:
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if found := re.search(what, self.out[self.at :]):
                self.at += found.end()
                return True
            if select.select([self.tty], [], [], 0.5)[0]:
                try:
                    self.out += os.read(self.tty, 65536).decode(errors="replace")
                except OSError:  # it ended
                    return bool(re.search(what, self.out[self.at :]))
        return False

    def asked(self, what: str, answer: str, wait: float = 60) -> None:
        if not self.sees(what, wait):
            raise SystemExit(f"it never asked {what}:\n{self.out}")
        os.write(self.tty, (answer + "\n").encode())


class Machine:
    """A new machine, with its own Docker and nothing of Ops OS."""

    python = ("env", "LD_LIBRARY_PATH=/opt/python", "python")

    def __init__(self, name: str, images: dict[str, str], *more: str) -> None:
        self.name = f"{NET}-{name}"
        got = run("docker", "run", "-d", "--privileged", "--name", self.name, "--hostname", f"{name}-pc", *more, MACHINE)
        must(got.returncode == 0, f"a new machine for {name}", got.stderr)
        until("  with its own Docker", lambda: self.run("docker", "info").returncode == 0)
        own = {k: images[k] for k in ("relay", "nats")}
        save = subprocess.Popen(["docker", "save", *own.values()], stdout=subprocess.PIPE)
        load = ["docker", "exec", "-i", self.name, "docker", "load", "-q"]
        subprocess.run(load, stdin=save.stdout, check=True, capture_output=True)
        said = yaml.safe_dump({"images": own})  # in place of a release, which would have them
        self.run("sh", "-c", f"mkdir -p /root/ops-os/{name} && cat > /root/ops-os/{name}/bundle.yaml", said=said)

    def run(self, *args: str, said: str | None = None) -> subprocess.CompletedProcess[str]:
        return run("docker", "exec", *(["-i"] if said else []), self.name, *args, said=said)

    def types(self, line: str, *env: str) -> Terminal:
        return Terminal("docker", "exec", "-it", *(x for e in env for x in ("-e", e)), self.name, "sh", "-c", line)

    def installs(self, line: str, *env: str) -> Terminal:
        t = self.types(line, *env)
        t.asked(r"What is this site for\?[\s\S]*Number", "1")
        t.asked(r"What does it read from\?[\s\S]*Number", "2")
        t.asked("Its base topic", "")
        t.asked(r"Install it\? Type yes", "yes")
        return t


def serve(folder: Path) -> int:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

    srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return int(srv.server_address[1])


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in PIECES:
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    p.add_argument("--tailscale", action="store_true", help="also try a machine that has to get on a tailnet first")
    p.add_argument("--installers", action="store_true", help="try the installers, and let-in under systemd, in place of the rest")
    p.add_argument("--machine", help="an image made before from machine.Dockerfile, where that can't be built")
    p.add_argument("--headscale", default="headscale/headscale:stable")
    a = p.parse_args()
    images = {k: str(getattr(a, k)) for k in (*PIECES, "nats", "influxdb")}
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    mesa, home, phone = top / "sites/mesa", top / "machine", Phone()
    mesa.mkdir(parents=True)
    at_hub = ["docker", "compose", "-f", str(home / "mesa/compose.yaml"), "--env-file", str(home / "mesa/secrets.env")]
    gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]
    web = top / "web"
    (web / "latest/download").mkdir(parents=True)
    shutil.copy(ROOT / "deploy/site/join.sh", web / "latest/download/join.sh")
    with tarfile.open(web / "relay.tar.gz", "w:gz") as tar:
        for part in ("deploy", "examples/kinds", "tools"):
            tar.add(ROOT / part, f"relay-trial/{part}", filter=lambda i: None if "__pycache__" in i.name else i)
    port = serve(web)
    source = f"OPS_OS_SOURCE=http://{gateway}:{port}/relay.tar.gz"
    env = {"OPS_OS_HOME": str(home), "OPS_OS_RELEASES": f"http://{gateway}:{port}"}
    tool, keeper = [sys.executable, str(TOOL)], None
    names: list[str] = []

    def secret(name: str) -> str:
        return re.search(rf"(?m)^{name}='(.+)'$", (home / "mesa/secrets.env").read_text())[1]  # type: ignore[index]

    def relay(path: str, body: dict[str, Any] | None = None) -> Any:
        """What Relay says."""
        try:
            return joining.call(8096, secret("RELAY_TOKEN"), path, body)
        except urllib.error.HTTPError as e:
            return {"status": e.code, "detail": e.read().decode()}
        except OSError as e:  # it starts again
            return {"status": 0, "detail": str(e), "joins": []}

    def at_hub_runs(site: str) -> Terminal:
        """Jo adds a site, at the hub's machine."""
        return Terminal("env", *(f"{k}={v}" for k, v in env.items()), *tool, "new-site", str(mesa), site)

    def row(site: str) -> dict[str, Any]:
        return next((j for j in relay("/api/joins")["joins"] if j["site"] == site), {})

    def new(name: str, *more: str) -> Machine:
        names.append(f"{NET}-{name}")
        return Machine(name, images, *more)

    def heard(m: Machine, site: str, there: str = "/root") -> None:
        """A device there says something, and the hub has it."""
        say = f"""import sys, re; sys.path.insert(0, "{there}/ops-os/.installer/deploy/site"); import trial
word = re.search(r"DEVICES_PASSWORD='(.+)'", open("{there}/.ops-os/{site}/secrets.env").read())[1]
trial.report(word, 7)"""
        got = m.run(*m.python, "-c", say)
        must(got.returncode == 0, f"a device at {site} says something", got.stderr)
        until("  and the hub has it", lambda: isinstance(x := relay(f"/api/messages?subject=z2m.{site}.*.*"), list) and x, 60)

    try:
        kind = "bare" if a.installers else "machine"
        make = (
            ["tag", a.machine, MACHINE]
            if a.machine
            else ["build", "-q", "-t", BARE if a.installers else MACHINE, "-f", f"{TOOL.parent}/{kind}.Dockerfile"]
        )
        got = run("docker", *make, *([] if a.machine else [str(web)]))
        must(got.returncode == 0, "the new machines' image", got.stderr)
        at = gateway
        if a.tailscale or a.installers:
            at = tailnet(a.headscale, top, gateway, names)
        (mesa / "bundle.yaml").write_text(yaml.safe_dump({"images": images}))
        answers = ["3", "mesa", "field", "5", "own", "2", f"http://{gateway}:{phone.port}", "jo", "jo-phone", "",
                   f"http://{gateway}:8110", "", "1", "1", at, "none", "yes", ""]  # fmt: skip
        got = run(*tool, "setup", str(mesa), said="\n".join(answers), env=env)
        must(got.returncode == 0 and "8097" in got.stdout, "a hub that takes new sites", got.stdout + got.stderr)
        if "systemd" not in got.stdout and "only while this runs" not in got.stdout:
            print("    systemd runs let-in here")
        else:
            must(not a.installers, "systemd runs let-in", got.stdout)
            keeper = subprocess.Popen([*tool, "let-in", str(mesa)], env=os.environ | env)
        end = time.monotonic() + 60  # the service has just started
        while "New sites can join" not in (got := run(*tool, "check", str(mesa), env=env)).stdout or got.returncode:
            if time.monotonic() > end:
                must(False, "check says so", got.stdout + got.stderr)
            time.sleep(1)
        must(True, "check says so")
        listens = run("curl", "-s", "--noproxy", "*", "-o", "/dev/null", "-w", "%{http_code}", f"http://{gateway}:8097/api/joins")
        must(listens.stdout == "404", "the port for new machines has nothing else on it", listens.stdout)

        if a.installers:
            names.append(f"{NET}-barn")
            tries_installers(images, at_hub_runs, heard, at, source)
            runs_by_systemd(mesa, [*tool, "up", str(mesa)], env)
            print("everything passed")
            return 0
        jo = at_hub_runs("barn")
        line = said_line(jo)
        print(f"    {re.sub('-[A-Z2-9]{28}$', '-…', line)}")
        barn = new("barn")
        wrong = barn.types(line[:-4] + "AAAA", source)
        must(wrong.sees("doesn't know this code"), "a wrong code gets nowhere", wrong.out)
        t = barn.installs(line, source)
        must(t.sees("It shows ((?:[0-9a-f]{4} ){3}[0-9a-f]{4})", 180), "barn is installed, and asks to join", t.out)
        seen = re.findall("It shows ((?:[0-9a-f]{4} ){3}[0-9a-f]{4})", t.out)[-1]
        asks = row("barn")
        must(asks["status"] == "asked" and asks["check"] == seen, "the hub shows the same check", json.dumps(asks))
        must(asks["asked"]["domains"] == ["z2m"] and asks["asked"]["machine"] == "barn-pc", "and what it would send")
        id_, secret_ = line.split()[-1].split("-")
        thief = joining.Hub(f"{gateway}:8097", f"{id_}-{secret_}")
        try:
            thief.say(join=asks["asked"] | {"key": links_key()})
            raise SystemExit("another machine got to use the code")
        except links.Failed as e:
            must("Another machine has used this code" in str(e), "another machine can't use the code")
        nats = (home / "mesa/nats.conf").read_text()
        must("BARN" not in nats, "nothing at the hub has it before a yes")
        got = relay(f"/api/joins/{asks['id']}/approve?by=sam", {"check": seen})
        must(got["status"] == 403, "somebody who may not can't say yes", json.dumps(got))
        must(
            jo.sees(f"barn wants to join, from the machine barn-pc[\\s\\S]*Check +{seen}"),
            "the hub asks Jo, with that check",
            jo.out,
        )
        jo.asked("Go on\\? Type yes", "yes")
        must(t.sees("barn is in, and linked to mesa", 180), "the hub lets it in, and it links", t.out)
        must(jo.sees("barn is in"), "the hub says so too", jo.out)
        heard(barn, "barn")
        until("and hears that barn is there",
              lambda: any(x["site"] == "barn" and x["status"] == "online" for x in relay("/api/sites")))  # fmt: skip

        jo = at_hub_runs("shack")
        line = said_line(jo)
        shack = new("shack")
        t = shack.installs(line, source)
        must(t.sees("It shows", 180), "another site asks", t.out)
        jo.asked("shack wants to join[\\s\\S]*Type yes", "no")
        must(t.sees("said no to shack at mesa"), "and hears Jo's no", t.out)
        must("SHACK" not in (home / "mesa/nats.conf").read_text(), "so the hub doesn't have it")
        run("docker", "rm", "-fv", shack.name)

        if a.tailscale:
            over_tailscale(new, at_hub_runs, heard, at, source)
        print("everything passed")
    except (SystemExit, AssertionError, OSError, KeyError):
        print(run(*at_hub, "logs", "--tail", "15", "relay", "nats").stdout[-9000:], file=sys.stderr)
        if a.installers:
            file, ctl = joining.unit("mesa")
            print(run(*ctl, "status", "--no-pager", "-l", "-n", "20", file.name).stdout, file=sys.stderr)
        raise
    finally:
        phone.srv.shutdown()
        if keeper:
            keeper.terminate()
        if not os.environ.get("KEEP"):
            os.environ.update(env)
            joining.keep_running("mesa", TOOL, mesa, home, wanted=False)
            run("docker", "rm", "-fv", *names)
            run(*at_hub, "down", "-v", "--timeout", "3")
            shutil.rmtree(top, ignore_errors=True)
    return 0


def said_line(jo: Terminal) -> str:
    """What to run at the new machine, from what the hub printed."""
    must(jo.sees(r"curl [^\r\n]*[\r\n]"), "the hub gives a line", jo.out)
    return re.findall(r"curl [^\r\n]*", jo.out)[-1]


def links_key() -> str:
    key = __import__("link_key")
    return str(key.public(key.new()))


def key_for_tailnet(name: str, *tag: str) -> str:
    got = run("docker", "exec", f"{NET}-headscale", "headscale", "preauthkeys", "create", "--user", "1", "-o", "json", *tag)
    must(got.returncode == 0, f"a key that works once, for {name}", got.stderr)
    return str(json.loads(got.stdout)["key"])


def tailnet(image: str, top: Path, gateway: str, names: list[str]) -> str:
    """A tailnet of its own, with this machine on it, and the rules of docs/how-to/add-a-site.md. Gives its address there."""
    (top / "headscale").mkdir()
    (top / "headscale/policy.json").write_text(json.dumps({
        "hosts": {"ops-hub": "100.64.0.1/32"}, "tagOwners": {"tag:ops-site": ["jo@"]}, "acls": [
            {"action": "accept", "src": ["jo@"], "dst": ["*:*"]},
            {"action": "accept", "src": ["tag:ops-site"], "dst": [f"ops-hub:{p}" for p in (7422, 8095, 8097)]}]}))  # fmt: skip
    (top / "headscale/config.yaml").write_text(yaml.safe_dump({
        "server_url": f"http://{gateway}:8085", "listen_addr": "0.0.0.0:8085", "noise": {"private_key_path": "/tmp/noise.key"},
        "policy": {"mode": "file", "path": "/etc/headscale/policy.json"},
        "prefixes": {"v4": "100.64.0.0/10"}, "database": {"type": "sqlite", "sqlite": {"path": "/tmp/db.sqlite"}},
        "derp": {"server": {"enabled": True, "region_id": 999, "region_code": "here", "region_name": "here",
                            "stun_listen_addr": "0.0.0.0:3478", "private_key_path": "/tmp/derp.key",
                            "automatically_add_embedded_derp_region": True}, "urls": [], "auto_update_enabled": False},
        "dns": {"magic_dns": False, "override_local_dns": False, "base_domain": "trial.example"}}))  # fmt: skip
    names += [f"{NET}-headscale", f"{NET}-tailscale"]
    got = run("docker", "run", "-d", "--name", names[-2], "-p", "8085:8085", "-p", "3478:3478/udp",
              "-v", f"{top}/headscale:/etc/headscale:ro", image, "serve")  # fmt: skip
    must(got.returncode == 0, "a server for a tailnet", got.stderr)
    until("  that answers", lambda: run("docker", "exec", names[-2], "headscale", "users", "create", "jo").returncode == 0)
    got = run("docker", "run", "-d", "--name", names[-1], "--network", "host", "--cap-add", "NET_ADMIN", "--cap-add", "NET_RAW",
              "--device", "/dev/net/tun", "--entrypoint", "tailscaled", "tailscale/tailscale:stable", "--state=mem:")  # fmt: skip
    must(got.returncode == 0, "Tailscale on the hub's machine", got.stderr)
    time.sleep(2)
    got = run("docker", "exec", names[-1], "tailscale", "up", "--timeout", "40s", "--accept-dns=false", "--login-server",
              f"http://{gateway}:8085", "--auth-key", key_for_tailnet("the hub"))  # fmt: skip
    must(got.returncode == 0, "  which is on the tailnet", got.stderr)
    return run("docker", "exec", names[-1], "tailscale", "ip", "-4").stdout.strip()


def over_tailscale(new: Any, at_hub_runs: Any, heard: Any, at: str, source: str) -> None:
    gateway = re.search(r"//([\d.]+):", source)[1]  # type: ignore[index]
    jo = at_hub_runs("mill")
    line = said_line(jo).replace("sh -s --", "sh -s -- --tailscale --tag tag:ops-site")
    mill = new("mill", "--device", "/dev/net/tun")
    mill.run("ip", "route", "add", "unreachable", "100.64.0.0/10")  # or it would get there through this machine's bridge
    must(not mill.run("ping", "-c1", "-W2", at).returncode == 0, "mill doesn't reach the hub")
    run("docker", "exec", "-d", mill.name, "tailscaled", "--state=mem:")
    key = key_for_tailnet("mill", "--tags", "tag:ops-site")
    t = mill.types(line, source, f"TS_LOGIN_SERVER=http://{gateway}:8085", f"TS_AUTHKEY={key}")
    t.asked("Tailscale is here.*[\\s\\S]*Type yes", "yes")
    t.asked(r"What is this site for\?[\s\S]*Number", "1")
    t.asked(r"What does it read from\?[\s\S]*Number", "2")
    t.asked("Its base topic", "")
    t.asked(r"Install it\? Type yes", "yes")
    must("isn't tag:ops-site" not in t.out, "mill is there as a site", t.out)
    must(t.sees("It shows", 180), "once it is on the tailnet, mill asks to join", t.out)
    jo.asked("mill wants to join[\\s\\S]*Type yes", "yes")
    must(t.sees("mill is in, and linked to mesa", 180), "and links in over it", t.out)
    heard(mill, "mill")
    gets = [p for p in (22, 7422, 8095, 8097, 8110, 1883) if mill.run("nc", "-z", "-w", "3", at, str(p)).returncode == 0]
    must(gets == [7422, 8095, 8097], "on the tailnet it reaches three ports at the hub, and no other", str(gets))


class Bare(Machine):
    """A machine as it comes: systemd, and Pat, who may use sudo. No Docker, and no uv."""

    python = ("/home/pat/.local/bin/uv", "run", "--no-project", "--with", "pyyaml", "--with", "nkeys", "python")

    def __init__(self, name: str) -> None:
        self.name = f"{NET}-{name}"
        got = run("docker", "run", "-d", "--privileged", "--cgroupns", "private", "--name", self.name, "--hostname", f"{name}-pc",
                  "--tmpfs", "/run", "-v", "/var/lib/docker", "-v", "/var/lib/containerd", BARE)  # fmt: skip
        must(got.returncode == 0, f"a new machine for {name}, with nothing on it", got.stderr)
        until("  that has started", lambda: run("docker", "exec", self.name, "systemctl", "is-system-running").stdout.strip()
              in ("running", "degraded"))  # fmt: skip
        lacks = self.run("sh", "-c", "command -v docker uv tailscale")
        must(lacks.returncode != 0 and not lacks.stdout, "  and no Docker, uv or Tailscale", lacks.stdout)

    def run(self, *args: str, said: str | None = None) -> subprocess.CompletedProcess[str]:
        return run("docker", "exec", *(["-i"] if said else []), "-u", "pat", "-w", "/home/pat", self.name, *args, said=said)

    def types(self, line: str, *env: str) -> Terminal:
        """Each is like a new sign-in: a group that Pat was put in since counts."""
        sets = [x for e in env for x in ("-e", e)]
        return Terminal("docker", "exec", "-it", *sets, "-u", "pat", "-w", "/home/pat", self.name, "sh", "-c", line)


def tries_installers(images: dict[str, str], at_hub_runs: Any, heard: Any, at: str, source: str) -> None:
    gateway = re.search(r"//([\d.]+):", source)[1]  # type: ignore[index]
    jo = at_hub_runs("barn")
    line = said_line(jo).replace("sh -s --", "sh -s -- --tailscale")
    barn = Bare("barn")
    must(run("docker", "exec", barn.name, "ip", "route", "add", "unreachable", "100.64.0.0/10").returncode == 0,
         "  which doesn't reach the hub")  # fmt: skip
    t = barn.types(line, source)
    t.asked("Docker isn't here[\\s\\S]*Type yes", "yes")
    ends = t.sees("This user may not use Docker[\\s\\S]*run the same line once more", 400)
    must(ends, "Docker's own installer puts it there", t.out)
    said = re.findall(r"Run: (sudo usermod [^\r\n]*)", t.out)[-1]
    got = barn.run("sh", "-c", said)
    must(got.returncode == 0, f"and Pat runs what it says: {said}", got.stderr)
    own = {k: images[k] for k in ("relay", "nats")}  # in place of a release, which would have them
    save = subprocess.Popen(["docker", "save", *own.values()], stdout=subprocess.PIPE)
    load = ["docker", "exec", "-i", barn.name, "docker", "load", "-q"]
    subprocess.run(load, stdin=save.stdout, check=True, capture_output=True)
    put = "mkdir -p ~/ops-os/barn && cat > ~/ops-os/barn/bundle.yaml"
    barn.run("sh", "-c", put, said=yaml.safe_dump({"images": own}))

    t = barn.types(line, source, f"TS_LOGIN_SERVER=http://{gateway}:8085", f"TS_AUTHKEY={key_for_tailnet('barn')}")
    t.asked("uv isn't here[\\s\\S]*Type yes", "yes")
    must(t.sees("Installs Tailscale with its own installer", 180), "uv's own installer puts it there, and the wizard runs", t.out)
    t.asked("Type yes", "yes")
    t.asked(r"What is this site for\?[\s\S]*Number", "1", 400)
    must(barn.run("tailscale", "ip", "-4").stdout.startswith("100."), "Tailscale's own installer puts it there, and it signs in")
    t.asked(r"What does it read from\?[\s\S]*Number", "2")
    t.asked("Its base topic", "")
    t.asked(r"Install it\? Type yes", "yes")
    must(t.sees("It shows", 180), "barn is installed, and asks to join", t.out)
    jo.asked("barn wants to join[\\s\\S]*Type yes", "yes")
    must(t.sees("barn is in, and linked to mesa", 180), "the hub lets it in, and it links", t.out)
    must(jo.sees("barn is in") and "Lets barn link in" not in jo.out, "  which the service under systemd did", jo.out)
    heard(barn, "barn", "/home/pat")


def runs_by_systemd(mesa: Path, up: list[str], env: dict[str, str]) -> None:
    file, ctl = joining.unit("mesa")

    def now(what: str) -> str:
        return run(*ctl, "show", file.name, "-P", what).stdout.strip()

    must(run(*ctl, "is-enabled", file.name).stdout.strip() == "enabled", "it starts with the machine")
    was = now("MainPID")
    run(*ctl, "kill", "-s", "KILL", file.name)
    until("  and again after it is killed", lambda: now("ActiveState") == "active" and now("MainPID") not in ("0", was))
    bundle = yaml.safe_load((mesa / "bundle.yaml").read_text())
    del bundle["joins"]
    (mesa / "bundle.yaml").write_text(yaml.safe_dump(bundle))
    got = run(*up, env=env)
    must(got.returncode == 0, "the hub takes no new sites any more", got.stdout + got.stderr)
    must(not file.exists() and now("ActiveState") != "active", "  and the service is gone", now("ActiveState"))
    said = run("curl", "-s", "--noproxy", "*", "-m", "3", "http://127.0.0.1:8097/")
    must(said.returncode != 0, "  and so is its port")


if __name__ == "__main__":
    sys.exit(main())
