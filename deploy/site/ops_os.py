# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "nkeys>=0.2"]
# ///
"""Install Ops OS at a site, as one thing.

    uv run deploy/site/ops_os.py setup sites/shed      # asks what the site is for, shows what it will do, and does it after a yes
    uv run deploy/site/ops_os.py check sites/shed      # what is wrong. Changes nothing
    uv run deploy/site/ops_os.py up sites/shed         # start it, or bring it in line with bundle.yaml
    uv run deploy/site/ops_os.py add-site shed ...     # at the hub: let a site link in. ``setup`` prints the whole line

The site's folder has ``bundle.yaml``, which a person can read, change and keep in Git. Secrets and the files made
from it are on the machine only, in ``~/.ops-os/<site>``. Docker runs the site, and this command isn't needed once it is up. Only
a site that sends its data to a hub can be installed this way so far. See https://areed145.github.io/relay/how-to/install-a-site/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import links  # noqa: E402
from links import Failed  # noqa: E402

link_key = __import__("link_key")  # in deploy/nats, which ``links`` puts on the path

RELEASES = "https://github.com/areed145/relay/releases"
GB = 10**9
ADDRESS = re.compile(r"[A-Za-z0-9._-]+(:\d{1,5})?")
KNOWN = {"site", "size", "project", "hub", "reads", "lattice", "store", "release", "images"}
Bundle = dict[str, Any]


# What a site can read from: the questions, and what each turns on


@dataclass(frozen=True)
class Ask:
    key: str
    question: str
    default: str = ""
    like: str = r"\S+"


@dataclass(frozen=True)
class Reads:
    what: str
    domains: dict[str, dict[str, str]]
    asks: list[Ask]
    bridge: Callable[[dict[str, str]], dict[str, Any]]
    secrets: dict[str, str] = field(default_factory=dict)  # asked for on the machine


def homeassistant(said: dict[str, str]) -> dict[str, Any]:
    shipped = yaml.safe_load((links.NATS.parent / "relay.leaf.yaml").read_text())
    one: dict[str, Any] = next(b for b in shipped["bridges"] if b["type"] == "homeassistant")
    return one | {"url": f"ws://{said['address']}/api/websocket", "token_env": "HA_TOKEN", "entities": {"scheme": "ha_entity"}}


def zigbee2mqtt(said: dict[str, str]) -> dict[str, Any]:
    route = {"match": f"{said['topic']}.*", "kind": "z2m.device.reported", "service": "zigbee2mqtt", "ref": "{1}"}
    return {"type": "mqtt", "routes": [route], "entities": {"scheme": "z2m_device"}}


def opcua(said: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "opcua",
        "service": "scada",
        "url": said["address"],
        "nodes": [{"under": said["under"]}],
        "entities": {"scheme": "scada_tag"},
    }


def weather(said: dict[str, str]) -> dict[str, Any]:
    return {"type": "nws", "url": f"https://api.weather.gov/alerts/active?zone={said['county']}"}


READS = {
    "homeassistant": Reads(
        "Home Assistant", {"ha": {"max_age": "30d"}},
        [Ask("address", "Its address and port", "homeassistant.local:8123", ADDRESS.pattern)],
        homeassistant, {"HA_TOKEN": "a long-lived access token from Home Assistant (your profile, Security)"}),
    "zigbee2mqtt": Reads(
        "Zigbee2MQTT, which will send to this machine", {"z2m": {"max_age": "7d"}},
        [Ask("topic", "Its base topic", "zigbee2mqtt", r"[A-Za-z0-9_-]+")], zigbee2mqtt),
    "opcua": Reads(
        "A control system, over OPC UA. It is only read", {"scada": {"max_age": "30d"}},
        [Ask("address", "Its address, such as opc.tcp://scada:4840", like=r"opc\.tcp://\S+"),
         Ask("under", "The folder its tags are under, such as nsu=urn:field;s=Wells")], opcua),
    "weather": Reads(
        "Weather warnings from the US National Weather Service, which then knows the county",
        {"outlook": {"max_age": "7d", "max_bytes": "10MB"}},
        [Ask("county", "The county, such as TXC057", like=r"[A-Z]{2}[CZ]\d{3}")], weather),
}  # fmt: skip

SECRETS = {"RELAY_NATS_PASSWORD", "SITE_NATS_PASSWORD", "DEVICES_PASSWORD", "RELAY_TOKEN", "LATTICE_TOKEN",
           link_key.NAME, link_key.READINGS,
           *(k for r in READS.values() for k in r.secrets)}  # fmt: skip


# The bundle


def read(folder: Path) -> Bundle:
    file = folder / "bundle.yaml"
    try:
        said = yaml.safe_load(file.read_text())
    except FileNotFoundError:
        raise Failed(f"{file} isn't there. Make it with: {me()} setup {folder}") from None
    except yaml.YAMLError as e:
        raise Failed(f"{file} can't be read: {e}") from None
    wrong = faults(said)
    if wrong:
        raise Failed("\n".join([f"{file} isn't right, and nothing was done:", *(f"- {x}" for x in wrong)]))
    return dict(said)


def faults(said: Any) -> list[str]:
    """What a person has to change in a bundle before it can be used."""
    if not isinstance(said, dict):
        return ["it has to be a list of settings, such as site: shed"]
    out = [f"{k}: isn't a setting" for k in sorted(set(map(str, said)) - KNOWN)]
    hub, reads = said.get("hub"), said.get("reads")
    if said.get("size") != "relay":
        out.append("size: only relay, a site that sends its data to a hub, can be installed so far (areed145/relay#735)")
    for key, value in (
        ("site", said.get("site")),
        ("project", said.get("project")),
        ("hub.site", hub.get("site") if isinstance(hub, dict) else None),
    ):
        if not isinstance(value, str) or not (links.SITE if key == "site" else links.NAME).fullmatch(value):
            first = ", and start with a letter" if key == "site" else ""
            out.append(f"{key}: has to be a name in lowercase letters, digits, - and _{first}")
    if said.get("site") in links.TAKEN:
        out.append(f"site: {said['site']} is a name that Ops OS or its files use for something else")
    if isinstance(hub, dict):
        if said.get("site") == hub.get("site"):
            out.append("site: the hub has that name")
        if not ADDRESS.fullmatch(str(hub.get("address", ""))):
            out.append("hub.address: has to be a name or an address, with :port if it isn't 7422")
    if not isinstance(reads, dict) or not reads:
        out.append(f"reads: has to name at least one of {', '.join(READS)}")
    else:
        for name, one in reads.items():
            if name not in READS:
                out.append(f"reads.{name}: isn't one of {', '.join(READS)}")
                continue
            asks = {a.key: a for a in READS[name].asks}
            one = one if isinstance(one, dict) else {}
            out += [f"reads.{name}.{k}: isn't a setting" for k in one if k not in asks]
            out += [f"reads.{name}.{k}: {a.question}" for k, a in asks.items() if not re.fullmatch(a.like, str(one.get(k, "")))]
    if not re.fullmatch(r"[1-9]\d*GB", str(said.get("store", ""))):
        out.append("store: has to be the most that messages may take on this disk, such as 10GB")
    if "lattice" in said and not re.fullmatch(r"https?://\S+", str(said["lattice"])):
        out.append("lattice: has to be the address of the hub's Lattice, such as http://hub:8095")
    images = said.get("images", {})
    if (
        not isinstance(images, dict)
        or set(images) - {"relay", "nats"}
        or not all(isinstance(x, str) and x for x in images.values())
    ):
        out.append("images: can name an image for relay and for nats")
    elif "release" not in said and set(images) != {"relay", "nats"}:
        out.append("release: has to name a release, such as 2027.01.05")
    return out


def domains(bundle: Bundle) -> dict[str, dict[str, str]]:
    return {d: keep for r in bundle["reads"] for d, keep in READS[r].domains.items()}


def address(bundle: Bundle) -> str:
    at = str(bundle["hub"]["address"])
    return at if ":" in at else f"{at}:7422"


def needed(bundle: Bundle) -> dict[str, str]:
    """The secrets a person has to give. The others are made here."""
    return {k: why for r in bundle["reads"] for k, why in READS[r].secrets.items()}


def made(bundle: Bundle) -> dict[str, Callable[[], str]]:
    def word() -> str:
        return "p" + secrets.token_hex(24)  # NATS can take one that starts with a digit for a number

    out: dict[str, Callable[[], str]] = dict.fromkeys(["RELAY_NATS_PASSWORD", "SITE_NATS_PASSWORD", "RELAY_TOKEN"], word)
    if "zigbee2mqtt" in bundle["reads"]:
        out["DEVICES_PASSWORD"] = word
    return out | {link_key.NAME: link_key.new, link_key.READINGS: link_key.new}


# What runs: three files and the secrets, on this machine only


def place(site: str) -> Path:
    return Path(os.environ.get("OPS_OS_HOME") or Path.home() / ".ops-os") / site


def relay_config(bundle: Bundle, folder: Path) -> dict[str, Any]:
    site, store, bridges = bundle["site"], bundle["store"], []
    for name, said in bundle["reads"].items():
        one: dict[str, Any] = READS[name].bridge(said) | {"name": f"{site}-{name}"}
        scheme = one.pop("entities", None)
        if scheme and "lattice" in bundle:
            one["entities"] = {
                "lattice": bundle["lattice"],
                "namespace": bundle["project"],
                "ref": f"{site}/{{ref}}",
                "token_env": "LATTICE_TOKEN",
            } | scheme
        bridges.append(one)
    kinds = ["/etc/relay/kinds", *(["/etc/relay/site/kinds"] if (folder / "kinds").is_dir() else [])]
    out = {
        "deployment": bundle["project"], "site": site, "namespace": bundle["project"], "service": "relay",
        "nats": {"servers": ["nats://nats:4222"], "user": "relay"},
        "store": "sqlite:////var/lib/relay/relay.db",
        "registry": {"mode": "strict", "paths": kinds},
        "topology": {"role": "leaf", "hub_site": bundle["hub"]["site"], "sites": [bundle["hub"]["site"], site],
                     "domains": domains(bundle), "site_buffer": {"max_age": "14d"}},
        "space": {"path": "/var/lib/relay", "min_free": "1GB", "max_store": store},
        "http": {"port": 8096},
        "bridges": bridges,
    }  # fmt: skip
    if "scada" in domains(bundle):  # naming one route takes the place of the default
        out["state"] = {"routes": [{"match": "scada.*.tag.changed", "ref": "tag", "value": "value",
                                    "attributes": "attributes", "changed": "changed"},
                                   *([{"match": "ha.*.state.changed"}] if "ha" in domains(bundle) else [])]}  # fmt: skip
    return out


def mark(*texts: str) -> dict[str, str]:
    """A label that changes with a container's files, so that Compose makes the container again when it hasn't got the newest."""
    return {"ops-os.files": hashlib.sha256("\0".join(texts).encode()).hexdigest()[:16]}


def compose(bundle: Bundle, images: dict[str, str], folder: Path, nats: str = "", relay: str = "") -> dict[str, Any]:
    def given(*names: str) -> dict[str, str]:
        return {n: f"${{{n}:?}}" for n in names}

    has, kinds = made(bundle), folder / "kinds"
    devices = "DEVICES_PASSWORD" in has
    lattice = {"LATTICE_TOKEN": "${LATTICE_TOKEN:-}"} if "lattice" in bundle else {}
    return {
        "name": f"ops-os-{bundle['site']}",
        "services": {
            "nats": {
                "image": images["nats"],
                "labels": mark(nats),
                "command": ["-c", "/etc/nats/site.conf"],
                "environment": given(*(x for x in has if x != "RELAY_TOKEN")),
                "ports": ["127.0.0.1:4222:4222", *(["1883:1883"] if devices else [])],
                "volumes": ["./nats.conf:/etc/nats/site.conf:ro", "nats-data:/data"],
                "restart": "unless-stopped",
            },
            "relay": {
                "image": images["relay"],
                "labels": mark(relay, *(f.read_text() for f in sorted(kinds.glob("**/*")) if f.is_file())),
                "environment": given("RELAY_NATS_PASSWORD", "RELAY_TOKEN", *needed(bundle)) | lattice
                | {"RELAY_CONFIG": "/etc/relay/relay.yaml"},
                "ports": ["127.0.0.1:8096:8096"],
                "volumes": ["./relay.yaml:/etc/relay/relay.yaml:ro", "relay-data:/var/lib/relay",
                            *([f"{kinds.resolve()}:/etc/relay/site/kinds:ro"] if kinds.is_dir() else [])],
                "depends_on": ["nats"],
                "restart": "unless-stopped",
            },
        },
        "volumes": {"nats-data": {}, "relay-data": {}},
    }  # fmt: skip


def read_secrets(site: str) -> dict[str, str]:
    file = place(site) / "secrets.env"
    if not file.exists():
        return {}
    pairs = [x.partition("=")[::2] for x in file.read_text().splitlines() if "=" in x and not x.startswith("#")]
    return {k: v.strip("'") for k, v in pairs if v.strip("'")}


def write(file: Path, text: str, mode: int = 0o644) -> None:
    """Whole or not at all, and never readable by others for a moment when it shouldn't be."""
    new = file.with_name(f".{file.name}.new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w") as f:
        f.write(text)
    new.chmod(mode)
    new.replace(file)


def write_secrets(site: str, values: dict[str, str]) -> None:
    for k, v in values.items():
        if re.search(r"['\s]", v):
            raise Failed(f"{k} can't have a space or a quote in it.")
    head = "# Secrets of this site. They stay on this machine: keep them out of Git and chat.\n"
    write(place(site) / "secrets.env", head + "".join(f"{k}='{v}'\n" for k, v in values.items()), 0o600)


# Releases


def fetch(name: str) -> dict[str, Any]:
    url = f"{RELEASES}/latest/download/release.json" if name == "latest" else f"{RELEASES}/download/ops-os-{name}/release.json"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return dict(json.load(r))
    except urllib.error.HTTPError as e:
        raise Failed(
            "No release of Ops OS has been published yet."
            if name == "latest"
            else f"There is no release {name} ({e.code} from {url})."
        ) from None
    except OSError as e:
        raise Failed(f"Couldn't ask GitHub for release {name}: {e}") from None


def find_images(bundle: Bundle) -> dict[str, str]:
    """Each image by its digest. One that the bundle names itself takes the release's place, and wasn't tested with the rest."""
    own = dict(bundle.get("images", {}))
    if set(own) == {"relay", "nats"}:
        return own
    kept = place(bundle["site"]) / "release.json"
    got = json.loads(kept.read_text()) if kept.exists() else {}
    if got.get("release") != bundle["release"]:
        got = fetch(str(bundle["release"]))
    return {"relay": got["pieces"]["relay"]["image"], "nats": got["nats"]["image"]} | own


# The machine


def docker(*args: str, check: bool = True, **kw: Any) -> subprocess.CompletedProcess[str]:
    # Compose takes a value from the shell before the one in secrets.env, and a person may well have an HA_TOKEN there
    env = {k: v for k, v in os.environ.items() if k not in SECRETS}
    got = subprocess.run(["docker", *args], capture_output=True, text=True, env=env, **kw)
    if check and got.returncode:
        raise Failed(f"docker {shlex.join(args[:6])} didn't work:\n{got.stderr.strip()[-1500:]}")
    return got


def of_site(site: str) -> list[str]:
    at = place(site)
    return ["compose", "-f", str(at / "compose.yaml"), "--env-file", str(at / "secrets.env")]


def answers(where: str, wait: float = 3) -> bool:
    host, _, port = where.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), wait):
            return True
    except (OSError, ValueError):
        return False


def machine(bundle: Bundle) -> tuple[list[str], list[str]]:
    """What stops an install here, and what only has to be known."""
    stops, notes = [], []
    if shutil.which("docker") is None:
        return ["Docker isn't installed: https://docs.docker.com/engine/install/"], []
    if docker("compose", "version", check=False).returncode:
        stops.append("Docker Compose isn't installed: https://docs.docker.com/compose/install/")
    if docker("info", check=False).returncode:
        return [*stops, "Docker isn't running, or this user may not use it"], []
    running = docker("ps", "-q", "--filter", f"label=com.docker.compose.project=ops-os-{bundle['site']}").stdout.strip()
    ports = {4222: "NATS", 8096: "Relay"} | ({1883: "MQTT"} if "zigbee2mqtt" in bundle["reads"] else {})
    if not running:
        stops += [
            f"Something else on this machine uses port {p}, which {what} needs"
            for p, what in ports.items()
            if answers(f"127.0.0.1:{p}", 1)
        ]
        free, want = shutil.disk_usage(Path.home()).free, int(bundle["store"][:-2]) * GB + GB
        if free < want:
            stops.append(
                f"The disk has {free / GB:.0f} GB free, and {want / GB:.0f} are needed. "
                "Free some, or make store smaller in bundle.yaml"
            )
    if not answers(address(bundle)):
        notes.append(
            f"The hub doesn't answer at {address(bundle)}. The site can start, and keeps 14 days of messages until it does"
        )
    return stops, notes


def missing(bundle: Bundle, have: dict[str, str]) -> dict[str, str]:
    return {k: why for k, why in needed(bundle).items() if not have.get(k)}


# The steps


def me() -> str:
    return f"uv run {shlex.quote(os.path.relpath(__file__))}"


def plan(bundle: Bundle, folder: Path, images: dict[str, str]) -> str:
    site, hub = bundle["site"], bundle["hub"]
    own = [x for x in ("relay", "nats") if x in bundle.get("images", {})]
    lines = [
        f"\n{site} sends its data to {hub['site']}.",
        "",
        "  Runs here",
        f"    Relay    reads from {', '.join(READS[r].what.split(',')[0] for r in bundle['reads'])}",
        f"    NATS     keeps 14 days of messages, up to {bundle['store']}, and sends them to {address(bundle)}",
        f"  Doesn't run here: no alarm goes off and nobody is paged from {site} while its link to {hub['site']} is down",
        "",
        f"  Release    {bundle.get('release', 'none')}"
        + (f", but {' and '.join(own)} from bundle.yaml, which wasn't tested with it" if own else ""),
        *(f"    {k:<8} {v}" for k, v in images.items()),
        f"  Writes     {folder / 'bundle.yaml'}",
        f"             {place(site)}, with the secrets",
    ]
    if "zigbee2mqtt" in bundle["reads"]:
        lines.append("  Opens      port 1883 to the local network, for Zigbee2MQTT")
    return "\n".join(lines)


def choose(question: str, options: list[str], default: str = "") -> str:
    print(f"\n{question}")
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    return ask("Number" + ("s, with commas between" if "all" in question else ""), default, r"[\d, ]+")


def ask(question: str, default: str = "", like: str = r".+") -> str:
    while True:
        said = input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default
        if re.fullmatch(like, said):
            return said
        print("  That doesn't look right. Try again, or stop with Ctrl-C: nothing has been changed.")


def questions(folder: Path, was: Bundle) -> Bundle:
    size = ask_size()
    if size != "relay":
        raise Failed("Only a site that sends its data to a hub can be installed this way so far. "
                     "The other two are planned: areed145/relay#735. "
                     "Nothing was changed.")  # fmt: skip
    hub, name = was.get("hub", {}), links.NAME.pattern
    guess = folder.resolve().name.lower()
    site = ask("\nThis site's name", was.get("site") or (guess if links.SITE.fullmatch(guess) else ""), links.SITE.pattern)
    out: Bundle = {"site": site, "size": size}
    out["hub"] = {"site": ask("The hub's name", hub.get("site", ""), name),
                  "address": ask("Its address, as this machine reaches it", hub.get("address", ""), ADDRESS.pattern)}  # fmt: skip
    out["project"] = ask("The project this site is part of (its namespace in Lattice)", was.get("project", "home"), name)
    names = list(READS)
    before = ",".join(str(names.index(r) + 1) for r in was.get("reads", {}) if r in names)
    picked: list[str] = []
    while not picked:
        said = choose("What does it read from? Name all.", [READS[r].what for r in names], before)
        numbers = [int(x) for x in re.findall(r"\d+", said)]
        picked = [names[n - 1] for n in dict.fromkeys(numbers)] if numbers and all(1 <= n <= len(names) for n in numbers) else []
    out["reads"] = {}
    for r in picked:
        had = was.get("reads", {}).get(r) or {}
        print(f"\n{READS[r].what.split(',')[0]}")
        out["reads"][r] = {a.key: ask(f"  {a.question}", had.get(a.key, a.default), a.like) for a in READS[r].asks}
    lattice = ask(
        "\nThe address of the hub's Lattice, which names what readings are about, or none",
        was.get("lattice", "none"),
        r"none|https?://\S+",
    )
    if lattice != "none":
        out["lattice"] = lattice
    free = shutil.disk_usage(Path.home()).free // GB
    out["store"] = was.get("store", f"{max(1, min(10, free // 2))}GB")
    return out


def ask_size() -> str:
    sizes = ["relay", "alone", "hub"]
    while True:
        said = choose("What is this site for?", [
            "It sends its data to a hub, which watches it. Its problems can wait while the link is down",
            "It works alone when it is cut off: its own alarms, cases and pages",
            "It is the hub, where the other sites come together",
        ])  # fmt: skip
        if said.strip() in ("1", "2", "3"):
            return sizes[int(said) - 1]


def setup(folder: Path) -> None:
    file = folder / "bundle.yaml"
    try:
        was = yaml.safe_load(file.read_text()) if file.exists() else {}
    except yaml.YAMLError as e:
        raise Failed(f"{file} can't be read: {e}\nPut it right, or take it away to start over.") from None
    was = {k: v for k, v in was.items() if v is not None} if isinstance(was, dict) else {}
    for part in ("hub", "reads", "images"):
        if not isinstance(was.get(part, {}), dict):
            raise Failed(f"{part} in {file} isn't a list of settings. Put it right, or take it out to be asked again.")
    bundle = questions(folder, was)
    if was and was.get("site") not in (None, bundle["site"]):
        raise Failed(f"{file} is about {was['site']}. Give {bundle['site']} a folder of its own. Nothing was changed.")
    bundle |= {k: was[k] for k in ("release", "images") if k in was}
    if "release" not in bundle and set(bundle.get("images", {})) != {"relay", "nats"}:
        bundle["release"] = fetch("latest")["release"]
    wrong = faults(bundle)
    if wrong:
        raise Failed("\n".join(["That can't be installed, and nothing was changed:", *(f"- {x}" for x in wrong)]))
    images = find_images(bundle)
    print(plan(bundle, folder, images))
    stops, notes = machine(bundle)
    lacks = missing(bundle, read_secrets(bundle["site"]))
    for head, lines in (
        ("Has to be put right first", stops),
        ("Good to know", notes),
        ("Will be asked for", [f"{v}" for v in lacks.values()]),
    ):
        if lines:
            print(f"\n  {head}\n" + "\n".join(f"    - {x}" for x in lines))
    if stops:
        raise Failed("\nNothing was changed.")
    if input("\nInstall it? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    folder.mkdir(parents=True, exist_ok=True)
    head = "# What this site runs. Change it here, and then: ops_os.py up <this folder>. No secrets in it.\n# https://areed145.github.io/relay/how-to/install-a-site/\n"
    write(file, head + yaml.safe_dump(bundle, sort_keys=False))
    have = read_secrets(bundle["site"])
    for name, why in lacks.items():
        while not have.get(name):
            have[name] = getpass.getpass(f"{why[0].upper()}{why[1:]}. It isn't shown: ").strip()
    keep(bundle, have)
    up(folder)


def keep(bundle: Bundle, have: dict[str, str]) -> None:
    """Writes the secrets, and makes those that only this site uses. One that is there is never made again."""
    at = place(bundle["site"])
    at.mkdir(parents=True, exist_ok=True)
    at.chmod(0o700)
    new = {k: make() for k, make in made(bundle).items() if not have.get(k)}
    if new or have != read_secrets(bundle["site"]):
        write_secrets(bundle["site"], have | new)


def up(folder: Path) -> None:
    bundle = read(folder)
    site, at = bundle["site"], place(bundle["site"])
    stops, notes = machine(bundle)
    have = read_secrets(site)
    stops += [f"{k} isn't in {at / 'secrets.env'}: {why}" for k, why in missing(bundle, have).items()]
    if stops:
        raise Failed("\n".join(["Not started:", *(f"- {x}" for x in stops)]))
    images = find_images(bundle)
    for image in images.values():
        if docker("image", "inspect", image, check=False).returncode:
            print(f"Fetching {image}", flush=True)
            got = docker("pull", image, check=False)
            if got.returncode:
                hint = "\nIf it is private, sign in first: docker login ghcr.io" if image.startswith("ghcr.io/") else ""
                raise Failed(f"Couldn't fetch {image}: {got.stderr.strip()[-500:]}{hint}")
    keep(bundle, have)
    if "images" not in bundle or set(bundle["images"]) != {"relay", "nats"}:
        kept = at / "release.json"
        if not kept.exists() or json.loads(kept.read_text()).get("release") != bundle["release"]:
            write(kept, json.dumps(fetch(str(bundle["release"])), indent=2))
    topics = [r["topic"] for k, r in bundle["reads"].items() if k == "zigbee2mqtt"]
    head = "# Made from bundle.yaml by ops_os.py. A change here is lost the next time.\n"
    nats = head + links.leaf(site, address(bundle), bundle["store"].replace("GB", "G"), topics)
    relay = head + yaml.safe_dump(relay_config(bundle, folder), sort_keys=False)
    write(at / "nats.conf", nats)
    write(at / "relay.yaml", relay)
    write(at / "compose.yaml", head + yaml.safe_dump(compose(bundle, images, folder, nats, relay), sort_keys=False))
    print("Starting", flush=True)
    started = docker(*of_site(site), "up", "-d", "--wait", "--wait-timeout", "120", check=False)
    if started.returncode:
        logs = docker(*of_site(site), "logs", "--no-log-prefix", "--tail", "15", check=False).stdout
        raise Failed(
            f"{site} didn't start:\n{started.stderr.strip()[-500:]}\n\n{logs}\nPut it right, and then: {me()} up {folder}"
        )
    print(f"{site} is running.")
    for n in notes:
        print(f"- {n}")
    joined(bundle, read_secrets(site))


def linked(site: str) -> int:
    got = docker(*of_site(site), "exec", "-T", "nats", "wget", "-qO-", "http://127.0.0.1:8222/leafz", check=False)
    return int(json.loads(got.stdout)["leafnodes"]) if not got.returncode else 0


def joined(bundle: Bundle, have: dict[str, str], wait: float = 12) -> None:
    until = time.monotonic() + wait
    while (n := linked(bundle["site"])) < 2 and time.monotonic() < until:
        time.sleep(1)
    if n >= 2:
        print(f"It is linked to {bundle['hub']['site']}.")
        return
    halves = [link_key.public(have[k]) for k in (link_key.NAME, link_key.READINGS)]
    print(f"\nIt isn't linked to {bundle['hub']['site']} yet. Run this there, in Relay's repo. Nothing in it is secret:\n\n"
          f"  uv run deploy/site/ops_os.py add-site {bundle['site']} --key {halves[0]} --readings-key {halves[1]} "
          f"--domains {','.join(domains(bundle))}\n\n"
          "Until then its messages are kept here.")  # fmt: skip


def check(folder: Path) -> None:
    bundle = read(folder)
    site, have = bundle["site"], read_secrets(bundle["site"])
    stops, notes = machine(bundle)
    stops += [f"{k} isn't in {place(site) / 'secrets.env'}: {why}" for k, why in missing(bundle, have).items()]
    own = bundle.get("images", {})
    notes += [f"{k} is {v} from bundle.yaml, which wasn't tested with the release" for k, v in own.items()]
    try:
        find_images(bundle)
    except Failed as e:
        stops.append(str(e))
    if (place(site) / "compose.yaml").exists() and not stops:
        n = linked(site)
        notes.append(
            f"It is running, and linked to {bundle['hub']['site']}"
            if n >= 2
            else f"It isn't running, or not linked to {bundle['hub']['site']}"
        )
    for x in [*stops, *notes]:
        print(f"- {x}")
    if stops:
        raise Failed(f"{len(stops)} to put right.")
    print("Nothing stops this site from running.")


# At the hub


def mounted(config: dict[str, Any], service: str, inside: str) -> Path:
    for v in config["services"][service].get("volumes", []):
        if v.get("type") == "bind" and v["target"] == inside:
            return Path(v["source"]).resolve()
    raise Failed(f"The hub's {service} doesn't get {inside} from a file on this machine.")


def add_site(a: argparse.Namespace) -> None:
    """Edits the two files that the hub runs on, has NATS check its own, and puts both back if the hub doesn't take them."""
    for k in (a.key, a.readings_key):
        if not links.KEY.fullmatch(k):
            raise Failed(f"{k} isn't the public half of a key: that starts with U and has 56 letters and digits.")
    if not links.SITE.fullmatch(a.site) or a.site in links.TAKEN:
        raise Failed(f"{a.site} can't be a site's name.")
    base = ["compose", *(x for f in a.compose for x in ("-f", str(f))), "--env-file", str(a.env_file)]
    config = json.loads(docker(*base, "config", "--format", "json").stdout)
    command = config["services"]["nats"].get("command") or []
    conf = command[command.index("-c") + 1] if "-c" in command else "/etc/nats/hub.conf"
    nats, relay = (
        mounted(config, "nats", conf),
        mounted(config, "relay", config["services"]["relay"]["environment"]["RELAY_CONFIG"]),
    )
    version = re.search(r"v(\d+)\.(\d+)\.(\d+)", docker(*base, "run", "--rm", "--no-deps", "-T", "nats", "--version").stdout)
    if not version or not holds(tuple(int(x) for x in version.groups())):
        raise Failed(
            "The hub needs NATS 2.14.10 or later (2.15.3 of the 2.15 ones): "
            "an older one doesn't hold a site's link to its limits."
        )
    was = {nats: nats.read_text(), relay: relay.read_text()}
    there = links.keys(was[nats], a.site)
    if there is None:
        text = links.add_to_nats(was[nats], a.site, a.key, a.readings_key)
    elif there == (a.key, a.readings_key) or not a.replace:
        if there != (a.key, a.readings_key):
            raise Failed(
                f"The hub knows {a.site} by other keys. If it has new ones, say --replace: "
                f" whoever has the old ones is then shut out."
            )
        text = was[nats]
    else:
        text = links.new_keys(was[nats], a.site, a.key, a.readings_key)
    new = {nats: text, relay: links.add_to_relay(was[relay], a.site, a.domains.split(","))}
    runs = {nats: "nats", relay: "relay"}
    late = [
        f for f in new if not loaded(base, runs[f], f)
    ]  # changed since it was read, by a person or by a try that was cut short
    if new == was and not late:
        print(f"The hub has {a.site} already. Nothing was changed.")
        return
    if nats in late:  # what the hub runs on is well, and this may not be
        try:
            tried(base, conf)
        except Failed as e:
            raise Failed(
                f"{nats} was changed before, and the hub hasn't loaded that. NATS doesn't take it. Nothing was changed.\n{e}"
            ) from None
    print(f"Lets {a.site} link in to this hub, and speak for itself only. NATS and Relay here start again, for some seconds.")
    print("".join(f"  Changes {f}\n" for f in new if new[f] != was[f]), end="")
    print("".join(f"  Also loads what was changed before in {f}\n" for f in late), end="")
    if not a.yes and input("Go on? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    for sig in (signal.SIGHUP, signal.SIGTERM):  # a connection that drops must not leave it half done
        signal.signal(sig, stop)
    begun: list[str] = []
    try:
        for f in new:
            if new[f] != was[f]:
                put(f, new[f])
        tried(base, conf)
        take(base, runs, begun)
    except (Failed, OSError, KeyboardInterrupt) as e:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):  # going back is not cut short
            signal.signal(sig, signal.SIG_IGN)
        raise Failed(f"The hub didn't take it: {e or 'stopped'}\n{go_back(base, was, runs, begun)}") from None
    print(f"{a.site} can link in now.")
    for f in new:
        if (
            subprocess.run(["git", "-C", str(f.parent), "ls-files", "--error-unmatch", f.name], capture_output=True).returncode
            == 0
        ):
            print(f"{f} is in Git: commit it, or the next update may undo this.")


def holds(version: tuple[int, ...]) -> bool:
    return version >= (2, 14, 10) and not (2, 15, 0) <= version < (2, 15, 3)


def put(file: Path, text: str) -> None:
    """A hub's file, whole or not at all, with the owner and mode it had."""
    had = file.stat()
    write(file, text, had.st_mode & 0o777)
    if os.geteuid() == 0:
        os.chown(file, had.st_uid, had.st_gid)


def tried(base: list[str], conf: str) -> None:
    """Has NATS read its file in a container of its own, which gets the file as it is now."""
    docker(*base, "run", "--rm", "--no-deps", "-T", "nats", "-c", conf, "-t")


def loaded(base: list[str], service: str, file: Path) -> bool:
    """Whether the service runs on this file, and has started since it last changed. ``git pull`` and editors put a new file in the
    old one's place, and an env file can name another one: a running container sees neither."""
    which = docker(*base, "ps", "-q", service).stdout.split()
    if not which:
        return False
    has = json.loads(docker("inspect", which[0]).stdout)[0]
    started = dt.datetime.fromisoformat(re.sub(r"\.\d+", "", has["State"]["StartedAt"]).replace("Z", "+00:00"))  # whole seconds
    mounts = any(Path(m["Source"]).resolve() == file for m in has["Mounts"])
    return mounts and bool(has["State"]["Running"]) and started.timestamp() > file.stat().st_ctime


def take(base: list[str], runs: dict[Path, str], begun: list[str]) -> None:
    """Has NATS, and then Relay, start on the files as they are, in new containers. NATS could read its file again as it runs, but it
    says nothing when it refuses, and it keeps a link that is up when its key is replaced. ``begun`` gets each that was stopped."""
    for file, service in runs.items():
        if loaded(base, service, file):
            continue
        time.sleep(max(0.0, file.stat().st_ctime + 1.1 - time.time()))  # so that whole seconds can tell
        begun.append(service)
        docker(*base, "up", "-d", "--wait", "--wait-timeout", "120", "--force-recreate", "--no-deps", "--no-build", service)
        time.sleep(2)  # NATS has no health check of its own, and one that stops does it at once
        if not loaded(base, service, file):
            logs = docker(*base, "logs", "--no-log-prefix", "--tail", "8", service, check=False).stdout
            raise Failed(f"{service} didn't start on {file}:\n{logs}")


def go_back(base: list[str], was: dict[Path, str], runs: dict[Path, str], begun: list[str]) -> str:
    """Puts each file back by itself, starts again only what was stopped for this, and says how that went."""
    wrong = []
    for file, text in was.items():
        try:
            if file.read_text() != text:
                put(file, text)
        except OSError as e:
            wrong.append(f"{file} could NOT be put back ({e}): take the lines about the site out by hand")
    if not wrong:
        try:
            take(base, {f: s for f, s in runs.items() if s in begun}, [])
        except (Failed, OSError) as e:
            wrong.append(f"Both files are as they were, but the hub DOESN'T RUN on them: {e}")
    return "\n".join(wrong) or "Both files are as they were, and the hub runs."


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = p.add_subparsers(dest="step", required=True)
    for name, what in (
        ("setup", "ask, show, and install after a yes"),
        ("check", "say what is wrong, and change nothing"),
        ("up", "start it from its bundle.yaml"),
    ):
        sub.add_parser(name, help=what).add_argument("folder", type=Path, help="the site's folder, such as sites/shed")
    s = sub.add_parser("add-site", help="at the hub: let a site link in")
    s.add_argument("site")
    s.add_argument("--key", required=True, help="the public half of the key of its link")
    s.add_argument("--readings-key", required=True, help="the same of its second link, for readings")
    s.add_argument("--domains", required=True, help="what it will send, such as ha,z2m")
    s.add_argument(
        "--compose", type=Path, action="append", help="the hub's compose file (default: deploy/docker-compose.hub.yml)"
    )
    s.add_argument(
        "--env-file", type=Path, default=links.NATS.parent / "hub.env", help="the hub's env file (default: deploy/hub.env)"
    )
    s.add_argument("--replace", action="store_true", help="the site has new keys")
    s.add_argument("--yes", action="store_true", help="don't ask")
    a = p.parse_args()
    try:
        if a.step == "add-site":
            a.compose = a.compose or [links.NATS.parent / "docker-compose.hub.yml"]
            add_site(a)
        else:
            {"setup": setup, "check": check, "up": up}[a.step](a.folder)
    except Failed as e:
        print(e, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
