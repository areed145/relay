"""Install a feeder with the wizard and join it to a test hub, with real containers, and cut the link once.

    python deploy/site/trial.py --relay relay:trial --nats nats:2.14.11-alpine

It is for a throwaway machine: it needs Docker and the ports of a site (4222, 8096, 1883) and of a hub's link (7422). What it
makes is in a temporary folder and in containers named ``ops-os-trial-*`` and ``ops-os-shed``, and goes when it is done.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / "ops_os.py"
sys.path.insert(0, str(HERE))
import links  # noqa: E402
from ops_os import fetch  # noqa: E402

link_key = __import__("link_key")


def run(*args: str, said: str | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # a session of its own has no terminal, so that the token is read from ``said`` too
    return subprocess.run(args, input=said, capture_output=True, text=True, env=os.environ | (env or {}), start_new_session=True)


def must(ok: object, what: str, more: str = "") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {what}", flush=True)
    if not ok:
        raise SystemExit(more or 1)


def until(what: str, ok: Callable[[], object], wait: float = 90) -> None:
    end = time.monotonic() + wait
    while not (got := ok()) and time.monotonic() < end:
        time.sleep(1)
    must(got, what)


def report(password: str, n: int) -> None:
    """One reading, as Zigbee2MQTT would send it: MQTT 3.1.1, by hand, so that the trial needs no library."""

    def field(x: bytes) -> bytes:
        return len(x).to_bytes(2, "big") + x

    def packet(kind: int, body: bytes) -> bytes:
        size, out = len(body), b""
        while True:
            size, low = divmod(size, 128)
            out += bytes([low | (128 if size else 0)])
            if not size:
                return bytes([kind]) + out + body

    with socket.create_connection(("127.0.0.1", 1883), 5) as s:
        s.sendall(
            packet(0x10, field(b"MQTT") + b"\x04\xc2\x00\x3c" + field(b"trial") + field(b"devices") + field(password.encode()))
        )
        assert s.recv(4)[3] == 0, "the site's NATS refused the device"
        s.sendall(packet(0x30, field(b"zigbee2mqtt/shed_door") + json.dumps({"n": n}).encode()) + packet(0xE0, b""))
        s.recv(1)


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--relay", help="the image of Relay to try (default: what the newest release has)")
    p.add_argument("--nats", default="nats:2.14.11-alpine", help="the image of NATS, with --relay")
    a = p.parse_args()
    bundle = f"images: {{relay: '{a.relay}', nats: '{a.nats}'}}\n"
    if not a.relay:
        newest = fetch("latest")
        bundle = f"release: {newest['release']}\n"
        a.relay, a.nats = newest["pieces"]["relay"]["image"], newest["nats"]["image"]
        print(f"Release {newest['release']}")
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    hub, site, home = top / "hub", top / "sites" / "shed", top / "machine"
    hub.mkdir()
    for f in ("relay.hub.yaml", "nats/hub.twolinks.conf"):
        shutil.copy(links.NATS.parent / f, hub)
    other, second = (link_key.public(link_key.new()) for _ in range(2))
    words = "".join(
        f"{k}=p{k.lower()}\n"
        for k in (
            "RELAY_NATS_PASSWORD",
            "LAKE_NATS_PASSWORD",
            "SYS_NATS_PASSWORD",
            "RELAY_TOKEN",
            "LAKE_HA_TOKEN",
            "INFLUX_TOKEN",
        )
    )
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
        },
        "volumes": {"nats-data": {}},
    }))  # fmt: skip
    at_hub = ["docker", "compose", "-f", str(hub / "compose.yaml"), "--env-file", str(hub / "hub.env")]
    env = {"OPS_OS_HOME": str(home)}
    at_site = ["docker", "compose", "-f", str(home / "shed/compose.yaml"), "--env-file", str(home / "shed/secrets.env")]
    tool = [sys.executable, str(TOOL)]

    def heard() -> list[int]:
        """What the hub has stored of the site's readings."""
        code = ("import json,os,urllib.request as u;r=u.Request('http://127.0.0.1:8096/api/messages?subject=z2m.shed.%3E&limit=100',"
                "headers={'Authorization':'Bearer '+os.environ['RELAY_TOKEN']});print(u.urlopen(r).read().decode())")  # fmt: skip
        got = run(*at_hub, "exec", "-T", "relay", "python", "-c", code)
        return sorted(int(x) for x in re.findall(r'"n":\s*(\d+)', got.stdout))

    try:
        got = run(*at_hub, "up", "-d", "--wait", "--wait-timeout", "120")
        must(
            got.returncode == 0,
            "a test hub runs, which doesn't know the site",
            got.stderr + run(*at_hub, "logs", "--tail", "20").stdout,
        )
        gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]

        site.mkdir(parents=True)
        (site / "bundle.yaml").write_text(bundle)
        before = (site / "bundle.yaml").read_text()
        answers = ["1", "shed", "lake", gateway, "home", "1,2", "homeassistant.invalid:8123", "", "none"]
        got = run(*tool, "setup", str(site), said="\n".join([*answers, "no", ""]), env=env)
        must(got.returncode and "Nothing was changed" in got.stderr, "without a yes the wizard stops", got.stdout + got.stderr)
        must(not home.exists() and (site / "bundle.yaml").read_text() == before, "and has changed nothing")
        must(
            "token" in got.stdout and "zigbee2mqtt" in got.stdout.lower(),
            "it showed what will run and what it will ask for",
            got.stdout,
        )

        got = run(*tool, "setup", str(site), said="\n".join([*answers, "yes", "a-secret-token", ""]), env=env)
        must(got.returncode == 0, "after a yes the site runs", got.stdout + got.stderr)
        line = re.search(r"add-site (shed .*)", got.stdout)
        must(line, "and it says what the hub needs", got.stdout)
        secret = (home / "shed/secrets.env").read_text()
        said = got.stdout + got.stderr + "".join(f.read_text() for f in top.rglob("*") if f.is_file() and f.name != "secrets.env")
        hidden = re.findall(r"^\w+='(.+)'$", secret, re.M)
        must(len(hidden) == 7 and not any(x in said for x in hidden), "no secret is on the screen or in another file")
        must((home / "shed/secrets.env").stat().st_mode & 0o77 == 0, "nobody else on the machine can read them")
        password = re.search(r"DEVICES_PASSWORD='(.+)'", secret)[1]  # type: ignore[index]

        report(password, 1)
        assert line is not None
        add = [
            *tool,
            "add-site",
            *line[1].split(),
            "--yes",
            "--compose",
            str(hub / "compose.yaml"),
            "--env-file",
            str(hub / "hub.env"),
        ]
        got = run(*add)
        must(got.returncode == 0, "the hub's part is that one command", got.stdout + got.stderr)
        until("a reading from before the site was joined reaches the hub", lambda: heard() == [1])
        got = run(*add)
        must(
            got.returncode == 0 and "Nothing was changed" in got.stdout,
            "a second time it changes nothing",
            got.stdout + got.stderr,
        )

        run(*at_hub, "stop", "nats")
        report(password, 2)
        report(password, 3)
        run(*at_hub, "start", "nats")
        until("what was said while the hub was away reaches it, once each", lambda: heard() == [1, 2, 3])

        got = run(*tool, "setup", str(site), said="\n".join(["1", *[""] * 8, "yes", ""]), env=env)
        must(
            got.returncode == 0 and "It is linked to lake" in got.stdout,
            "the wizard again starts from what was said, and keeps the keys",
            got.stdout + got.stderr,
        )
        must((home / "shed/secrets.env").read_text() == secret, "and asks for no secret twice")
        report(password, 4)
        until("and the site goes on", lambda: heard() == [1, 2, 3, 4])
        got = run(*tool, "check", str(site), env=env)
        must(got.returncode == 0 and "linked to lake" in got.stdout, "check says so", got.stdout + got.stderr)

        def links_up() -> int:
            got = run(*at_site, "exec", "-T", "nats", "wget", "-qO-", "http://127.0.0.1:8222/leafz")
            return int(json.loads(got.stdout)["leafnodes"]) if got.returncode == 0 else 0

        (site / "bundle.yaml").write_text((site / "bundle.yaml").read_text().replace("homeassistant.invalid", "other.invalid"))
        run(*at_site, "pause", "relay")  # an ``up`` that is cut short: the files are new, and the container is not
        cut = subprocess.Popen(
            [*tool, "up", str(site)], env=os.environ | env, stdout=subprocess.PIPE, text=True, start_new_session=True
        )
        assert cut.stdout is not None
        while "Starting" not in (cut.stdout.readline() or "Starting"):
            pass
        cut.kill()
        run(*at_site, "unpause", "relay")
        got = run(*tool, "up", str(site), env=env | {"RELAY_TOKEN": "from-the-shell"})
        inside = run(*at_site, "exec", "-T", "relay", "sh", "-c", "cat /etc/relay/relay.yaml; echo $RELAY_TOKEN").stdout
        must(
            got.returncode == 0 and "other.invalid" in inside,
            "after an up that was cut short, the next one runs what the bundle says",
            got.stderr,
        )
        must("from-the-shell" not in inside, "and a token in the shell doesn't take the place of the site's")

        on_hub = add[add.index("--yes") :]
        fresh = [link_key.public(link_key.new()) for _ in range(2)]
        swap = ["add-site", "shed", "--key", fresh[0], "--readings-key", fresh[1], "--domains", "ha,z2m", *on_hub]
        must("--replace" in run(*tool, *swap).stderr, "the hub asks before it shuts out a key")
        got = run(*tool, *swap, "--replace")
        must(got.returncode == 0, "and takes another when told", got.stdout + got.stderr)
        time.sleep(12)
        must(links_up() == 0, "whoever has the old key is out at once")
        got = run(*add, "--replace")
        until("and the site is back when its own key is", lambda: got.returncode == 0 and links_up() == 2)

        conf = hub / "hub.twolinks.conf"
        text = conf.read_text()
        conf.unlink()  # as ``git pull`` and editors do: another file under the same name, which the running container doesn't see
        conf.write_text(text.replace("max_file_store: 10G", "max_file_store: 11G"))
        got = run(*add)
        seen = run(*at_hub, "exec", "-T", "nats", "cat", "/etc/nats/hub.conf").stdout
        must(
            got.returncode == 0 and "11G" in seen and "Also loads" in got.stdout,
            "a file the hub hadn't read is read",
            got.stdout + got.stderr,
        )

        def nats_is() -> str:
            return run(*at_hub, "ps", "-q", "nats").stdout.strip()

        good = conf.read_text()
        was = nats_is()
        conf.write_text(good.replace("listen: 0.0.0.0:7422", "listen: $NOT_SET"))  # as a pull that needs a new line in hub.env
        got = run(*add)
        must(
            got.returncode and "hasn't loaded that" in got.stderr,
            "an earlier change that NATS refuses is said",
            got.stdout + got.stderr,
        )
        must(
            nats_is() == was and run(*at_hub, "exec", "-T", "nats", "true").returncode == 0,
            "and the hub goes on with what it had",
        )
        conf.write_text(good)
        moved = hub / "moved.conf"  # the hub is told to run on another file, and nobody has started it on that yet
        moved.write_text(good)
        made = hub / "compose.yaml"
        made.write_text(made.read_text().replace("./hub.twolinks.conf", "./moved.conf"))
        got = run(*add)
        source = run("docker", "inspect", "-f", "{{json .Mounts}}", nats_is()).stdout
        must(
            got.returncode == 0 and "moved.conf" in source,
            "a hub that was given another file runs on that one",
            got.stdout + got.stderr,
        )
        conf = moved
        kept = {f: f.read_text() for f in hub.iterdir()}
        barn = [*tool, "add-site", "barn", *add[add.index("shed") + 1 :]]  # with shed's keys, which only NATS finds
        got = run(*barn)
        must(
            "Duplicate nkey" in got.stderr and "as they were" in got.stderr,
            "what the hub's NATS refuses is undone",
            got.stderr,
        )
        new = ["add-site", "barn", "--key", fresh[0], "--readings-key", fresh[1], "--domains", "ha", *on_hub]
        cut = subprocess.Popen([*tool, *new], stderr=subprocess.PIPE, text=True, start_new_session=True)
        while "BARN" not in conf.read_text():
            time.sleep(0.05)
        cut.send_signal(signal.SIGHUP)
        said = cut.communicate(timeout=180)[1]
        must("as they were" in said, "so is one that is cut off halfway", said)
        must(kept == {f: f.read_text() for f in hub.iterdir()}, "and the hub's files are what they were")
        report(password, 5)
        until("and the hub goes on as before", lambda: heard() == [1, 2, 3, 4, 5])
        run(*at_site, "down", "-v")  # the machine is gone, and a new one is set up in its place
        shutil.rmtree(home)
        got = run(*tool, "setup", str(site), said="\n".join(["1", *[""] * 8, "yes", "a-secret-token", ""]), env=env)
        line = re.search(r"add-site (shed .*)", got.stdout)
        must(got.returncode == 0 and line, "a new machine takes the site over, with keys of its own", got.stdout + got.stderr)
        assert line is not None
        again = [*tool, "add-site", *line[1].split(), *add[add.index("--yes") :]]
        must("--replace" in run(*again).stderr, "the hub asks before it shuts out the old machine")
        got = run(*again, "--replace")
        must(got.returncode == 0, "and takes the new ones when told", got.stdout + got.stderr)
        password = re.search(r"DEVICES_PASSWORD='(.+)'", (home / "shed/secrets.env").read_text())[1]  # type: ignore[index]
        report(password, 6)
        until("the hub hears the new machine, and keeps what the old one said", lambda: heard() == [1, 2, 3, 4, 5, 6])
        print("everything passed")
    finally:
        for at in (at_site, at_hub):
            run(*at, "down", "-v", "--timeout", "5")
        shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
