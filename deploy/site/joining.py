"""A new site joins with one line (#874): what a hub's bundle says about it, the hub's part, and the new machine's.

The code and the yes are Relay's (``src/relay/joins.py``). Here is what runs on the two machines, outside the containers:

- ``let_in_loop``, at the hub: asks its Relay what a person approved, and runs ``add-site`` for that and nothing else. It is a
  service of systemd's, so Relay doesn't have to control Docker.
- ``new_site``, at the hub: a person gets the line, and says yes or no once the new machine asks.
- ``Hub``, at the new machine: says what this site wants, signed with the code, and hears how that went.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import pwd
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import tailnet
from links import Failed

Bundle = dict[str, Any]
PORT = 8097
HOST = re.compile(r"[A-Za-z0-9._-]+")
CODE = re.compile(r"([A-Z2-9]{6})-([A-Z2-9]{28})")
LINGERS = Path("/var/lib/systemd/linger")  # who has a service go on after they sign out
EVERY = 3.0  # seconds between two looks, at both machines


# The hub's bundle: joins: {address: 100.64.0.1, tailscale: true, people: [jo]}


def faults(said: Bundle) -> list[str]:
    own = said.get("joins")
    if "joins" not in said:
        return []
    if not isinstance(own, dict):
        return ["joins: has to be a list of settings, such as address: ops-hub"]
    out = [f"joins.{k}: isn't a setting" for k in own if k not in ("address", "tailscale", "tag", "people")]
    if not HOST.fullmatch(str(own.get("address", ""))):
        out.append("joins.address: has to be how a new machine reaches this one: a name or an address, without a port")
    if not isinstance(own.get("tailscale", False), bool):
        out.append("joins.tailscale: has to be true or false")
    if "tag" in own and not (own.get("tailscale") is True and tailnet.TAG.fullmatch(str(own["tag"]))):
        out.append("joins.tag: is for tailscale: true, and has to be one of the tailnet's tags, such as tag:ops-site")
    may, known = own.get("people", []), said.get("people")
    good = isinstance(may, list) and isinstance(known, dict) and all(p in known for p in may)
    if not good or ("people" in own and not may):
        out.append("joins.people: has to name some of the people of this site")
    return out


def config(bundle: Bundle, releases: str) -> dict[str, Any]:
    """What Relay is told. It passes ``tell`` on to a new machine as it is."""
    own, release = bundle["joins"], bundle.get("release")
    at = f"{releases}/download/ops-os-{release}/join.sh" if release else f"{releases}/latest/download/join.sh"
    tell = {"project": bundle["project"], "address": own["address"], "lattice": f"http://{own['address']}:8095"}
    over = f" --tailscale{' --tag ' + own['tag'] if 'tag' in own else ''}" if own.get("tailscale") else ""
    return {"people": own.get("people") or [next(iter(bundle["people"]))], "address": own["address"], "port": PORT,
            "command": f"curl -fsSL {at} | sh -s --{over}",
            "tell": tell | ({"release": str(release)} if release else {})}  # fmt: skip


def question(was: Bundle, people: list[str], ask: Callable[..., str], choose: Callable[..., str]) -> Bundle:
    had = was.get("joins", {})
    before = ("2" if had.get("tailscale") else "1") if had else "3"
    said = choose("New sites can join with one line to run there, and a yes from you. How do they reach this machine?", [
        "Over a network or a VPN that is there already",
        "Over Tailscale. A new machine that isn't on it yet is offered it",
        "No new sites that way",
    ], before).strip()  # fmt: skip
    if said not in ("1", "2"):
        return {}
    over = said == "2"

    def agree(what: str) -> bool:
        return ask(f"  This machine isn't on Tailscale yet. {what} Type yes", "no") == "yes"

    here = None
    if over:
        try:
            here = tailnet.connect(agree)
        except Failed as e:  # the other answers stay, and this one needs only the address
            print(f"  {e}\n  Put this machine on Tailscale before you add a site.")
    at = ask("  This machine's name or address there", here or had.get("address") or socket.gethostname(), HOST.pattern)
    may = [p for p in had.get("people", []) if p in people]
    tag = {"tag": had["tag"]} if over and "tag" in had else {}
    return {"joins": {"address": at} | ({"tailscale": True} if over else {}) | tag | ({"people": may} if may else {})}


# At the hub: the one thing that runs outside the containers


def call(port: int, token: str, path: str, body: Any = None) -> Any:
    ask = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})  # fmt: skip
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=10) as r:
        return json.load(r)


def add(one: dict[str, Any], tool: Path, folder: Path) -> str | None:
    """Has ``add-site`` let it in, and says why that didn't work."""
    wants = one["asked"]
    line = [sys.executable, str(tool), "add-site", one["site"], "--key", wants["key"], "--readings-key", wants["readings_key"],
            "--domains", ",".join(wants["domains"]), *(["--works-alone"] if wants["alone"] else []), "--folder", str(folder),
            "--yes"]  # fmt: skip
    got = subprocess.run(line, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    print((got.stdout + got.stderr).strip(), flush=True)
    return (got.stderr.strip() or "add-site stopped") if got.returncode else None


def let_in_loop(token: Callable[[], str], tool: Path, folder: Path) -> None:
    told = ""
    while True:
        try:
            for one in call(8096, token(), "/api/joins/approved"):
                print(f"{one['decided_by']} lets {one['site']} in", flush=True)
                problem = add(one, tool, folder)
                say(one, problem, token)
            told = ""
        except (OSError, ValueError, KeyError, Failed) as e:  # Relay is away or starts again, or compose can't be asked now
            if str(e) != told:
                print(f"Can't ask Relay: {e}", flush=True)
            told = str(e)
        time.sleep(EVERY)


def say(one: dict[str, Any], problem: str | None, token: Callable[[], str]) -> None:
    until = time.monotonic() + 180  # Relay has just started again
    while True:
        try:
            call(8096, token(), f"/api/joins/{one['id']}/done", {"problem": problem})
            return
        except OSError as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 409:
                return  # somebody else here let it in meanwhile, and said so
            if isinstance(e, urllib.error.HTTPError) and e.code < 500 or time.monotonic() > until:
                raise
            time.sleep(1)


def plain(text: str) -> str:
    """Nothing that a new machine says may move the cursor or hide a line: a person says yes to what they read."""
    return "".join(c if c.isprintable() else " " for c in text)


def new_site(name: str, by: str, token: Callable[[], str], tool: Path, folder: Path, agree: Callable[[str], bool]) -> None:
    """A person at the hub adds a site: gives the line to run there, waits for its machine, and takes the yes."""

    def relay(path: str, body: Any = None) -> Any:
        """Relay's answer, or why it says no. While it starts again, this waits."""
        until = time.monotonic() + 180
        while True:
            try:
                return call(8096, token(), f"/api/joins{path}", body)
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise Failed(f"Relay says no: {json.load(e).get('detail', e)}") from None
                why = str(e)
            except OSError as e:
                why = str(e)
            if time.monotonic() > until:
                raise Failed(f"Relay doesn't answer on this machine: {why}")
            time.sleep(1)

    who = f"by={urllib.parse.quote(by)}"
    there = {j["status"]: j for j in relay("")["joins"] if j["site"] == name}
    one = there.get("asked") or there.get("failed") or there.get("approved")
    if one is None:
        if "invited" in there:
            print("The line that was given before stops working, and this one takes its place.")
        one = relay(f"?{who}", {"site": name})
        print("Run this on the new machine. It works once, for a day, and lets nobody in until you say yes here:")
        print(f"\n{one['line']}\n")
        print("Waiting for it. You can stop with Ctrl-C and run this again once it has asked.", flush=True)
    key, told = one["id"], ""
    while True:
        said = relay("")
        one = next((j for j in said["joins"] if j["id"] == key), None)
        if one is None or one["status"] in ("expired", "refused"):
            raise Failed(f"{name} isn't waiting any more: its line ran out, was called off, or a newer one took its place.")
        if one["status"] == "joined":
            print(f"{name} is in.")
            return
        if one["status"] in ("asked", "failed"):
            a = one["asked"]
            words = f" ({plain(', '.join(a['reads']))})" if a["reads"] else ""
            if one["status"] == "failed":
                print(f"\nIt didn't get in: {one['problem']}")
            print(f"\n{name} wants to join, from the machine {plain(a['machine']) or 'without a name'}.\n"
                  f"  Sends   {plain(', '.join(a['domains']))}{words}\n"
                  f"  Alarms  {'it works alone, and pages its own people' if a['alone'] else 'the hub watches it'}\n"
                  f"  Check   {one['check']}, which the new machine has to show too")  # fmt: skip
            if not agree("Let it in?"):
                relay(f"/{key}/refuse?{who}", {"reason": ""})
                raise Failed(f"{name} stays out.")
            relay(f"/{key}/approve?{who}", {"check": one["check"]})
        elif one["status"] == "approved":
            if told != "approved":
                print("The hub lets it in now: a few seconds.", flush=True)
            if said["problem"]:  # no service here does it, which Relay knows after half a minute
                say(one, add(one, tool, folder), token)
        told = one["status"]
        time.sleep(EVERY)


def unit(site: str) -> tuple[Path, list[str]]:
    name = f"ops-os-{site}-let-in.service"
    if os.geteuid() == 0:
        return Path("/etc/systemd/system") / name, ["systemctl"]
    return Path.home() / ".config/systemd/user" / name, ["systemctl", "--user"]


def keep_running(site: str, tool: Path, folder: Path, home: Path, wanted: bool) -> str | None:
    """Has systemd run ``let-in``, or stops that. Gives what a person has to do where there is no systemd."""
    uv = os.environ.get("UV") or shutil.which("uv")  # whoever has none runs this with a Python that has what it needs
    line = [*([uv, "run"] if uv else [sys.executable]), str(tool), "let-in", str(folder)]
    file, ctl = unit(site)
    if shutil.which("systemctl") is None or not Path("/run/systemd/system").is_dir():
        todo = f"New sites get in only while this runs here, so have it start with the machine: {shlex.join(line)}"
        return todo if wanted else None
    if not wanted:
        if file.exists():
            subprocess.run([*ctl, "disable", "--now", file.name], capture_output=True)
            file.unlink()
        return None
    passed = ("PATH", "HOME", "OPS_OS_RELEASES", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")
    given = {k: os.environ[k] for k in passed if k in os.environ} | {"OPS_OS_HOME": str(home)}
    given = {k: v.replace("%", "%%") for k, v in given.items()}
    quoted = " ".join('"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"' for x in line)
    sets = "".join(f'Environment="{k}={v}"\n' for k, v in given.items())
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"""# Made by ops_os.py. Lets a new site in to {site} after a person's yes, and does nothing else.
[Unit]
Description=Ops OS: lets new sites in to {site}
After=docker.service network-online.target

[Service]
ExecStart={quoted}
{sets}Restart=always
RestartSec=5

[Install]
WantedBy={"multi-user" if os.geteuid() == 0 else "default"}.target
""")
    for step in ([*ctl, "daemon-reload"], [*ctl, "enable", file.name], [*ctl, "restart", file.name]):
        got = subprocess.run(step, capture_output=True, text=True)
        if got.returncode:
            return (f"systemd didn't take {file.name} ({got.stderr.strip()[-300:]}), so new sites get in only while this runs: "
                    f"{shlex.join(line)}")  # fmt: skip
    me = pwd.getpwuid(os.geteuid()).pw_name
    if os.geteuid() == 0 or (LINGERS / me).exists():
        return None
    # by name: a shell that isn't a session of systemd's, such as in a script, has none to find this person by
    if subprocess.run(["loginctl", "enable-linger", me], capture_output=True).returncode:
        return f"New sites can join, until {me} signs out here. So that it goes on then, run: sudo loginctl enable-linger {me}"
    return None


# At the new machine


def sign(secret: str, *parts: bytes) -> str:
    """As in ``src/relay/joins.py``."""
    return hmac.new(secret.encode(), b"\n".join(parts), hashlib.sha256).hexdigest()


def check(site: str, wants: dict[str, Any]) -> str:
    """As in ``src/relay/joins.py``. Worked out here and not taken from the answer, which is what a person compares it with."""
    said = [site, wants["key"], wants["readings_key"], "alone" if wants["alone"] else "feeds", ",".join(sorted(wants["domains"]))]
    got = hashlib.sha256("\n".join(said).encode()).hexdigest()
    return " ".join(got[i : i + 4] for i in range(0, 16, 4))


def reaches(at: str, wait: float = 5) -> bool:
    host, _, port = at.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), wait):
            return True
    except (OSError, ValueError):
        return False


def connect(at: str, over_tailscale: bool, tag: str | None, agree: Callable[[str], bool]) -> None:
    """Makes sure that the hub can be reached. A machine that reaches it already is asked nothing."""
    if reaches(at):
        if said := tailnet.untagged(tag):
            print(said)
        return
    if not over_tailscale:
        raise Failed(f"The hub doesn't answer at {at}. This machine has to be on its network, or on a VPN to it.")
    print(f"This machine doesn't reach the hub at {at} yet.")
    host = at.rpartition(":")[0]
    tailnet.connect(agree, tag, host)
    until = time.monotonic() + 45
    while not reaches(at):
        if time.monotonic() > until:
            raise Failed(f"This machine is on Tailscale, but the hub doesn't answer at {at}. Is it the same tailnet, and do its "
                         "rules let this machine reach ports 7422, 8095 and 8097 there?"
                         + (" If it was on Tailscale before, have it take routes: sudo tailscale set --accept-routes"
                            if tailnet.routed(host) else ""))  # fmt: skip
        time.sleep(1)
    if said := tailnet.untagged(tag):
        print(said)


class Hub:
    def __init__(self, at: str, code: str) -> None:
        found = CODE.fullmatch(code)
        if not found:
            raise Failed("That isn't a whole code. Copy the line again, all of it.")
        self.at, self.id, self.secret = at, found[1], found[2]

    def say(self, **said: Any) -> dict[str, Any]:
        """One question, and the hub's answer. Whoever is in between can't read the code, or answer in the hub's place."""
        body = json.dumps(said | {"nonce": secrets.token_hex(16)}).encode()  # so an old answer isn't taken for this one's
        mine = sign(self.secret, b"ask", self.id.encode(), body)
        ask = urllib.request.Request(f"http://{self.at}/join/{self.id}", body, {"Relay-Signature": mine})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=15) as r:
                answer, theirs = r.read(65536), r.headers.get("Relay-Signature", "")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Failed("The hub doesn't know this code. It ran out or was called off. Get a new line at the hub.") from None
            raise
        if not hmac.compare_digest(sign(self.secret, b"answer", mine.encode(), answer), theirs):
            raise Failed("Something that isn't the hub answered. Nothing was sent that it could use.")
        got: dict[str, Any] = json.loads(answer)
        if "status" not in got:
            raise Failed(f"The hub says no: {got.get('problem')}")
        return got

    def ask_to_join(self, wants: dict[str, Any]) -> None:
        """Asks, and waits for a person's answer."""
        told = ""
        while True:
            try:
                got = self.say(join=wants)
            except (OSError, ValueError):  # the hub starts again while it lets the site in
                time.sleep(EVERY)
                continue
            status, where, mine = got["status"], f"{got['site']} at {got['hub']}", check(got["site"], wants)
            if status != "joined" and got.get("check") != mine:
                raise Failed("The hub has something else than what this machine asked for. Say no there, and get a new line.")
            if status == "joined":
                return
            if status == "refused":
                raise Failed(f"Somebody said no to {where}{': ' + got['problem'] if got.get('problem') else ''}.")
            words = {
                "asked": f"Now say yes at the hub, where the line came from. It shows {mine} too.\n"
                "You can stop waiting with Ctrl-C: the site links in by itself once it may.",
                "approved": "Somebody said yes. The hub lets it in now.",
                "failed": f"The hub didn't take it: {got.get('problem')}\nOnce that is put right, say yes again at the hub.",
            }
            if status != told:
                print(f"\n{words.get(status, status)}", flush=True)
            told = status
            time.sleep(EVERY)
