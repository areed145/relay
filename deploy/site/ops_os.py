# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "nkeys>=0.2", "tzdata"]
# ///
"""Install Ops OS at a site, as one thing.

    uv run deploy/site/ops_os.py setup sites/shed      # asks what the site is for, shows what it will do, and does it after a yes
    uv run deploy/site/ops_os.py check sites/shed      # what is wrong. Changes nothing
    uv run deploy/site/ops_os.py up sites/shed         # start it, or bring it in line with bundle.yaml
    uv run deploy/site/ops_os.py new-site sites/mesa barn  # at the hub: the line for a new site, and your yes once it asks
    uv run deploy/site/ops_os.py join <hub> <code>     # at a new site: what that line runs
    uv run deploy/site/ops_os.py add-site shed ...     # at the hub: let a site link in. ``setup`` prints the whole line
    uv run deploy/site/ops_os.py add-neighbor shed ... # at a neighbor: send a page for that site when it can't. The same

The site's folder has ``bundle.yaml``, which a person can read, change and keep in Git. Secrets and the files made
from it are on the machine only, in ``~/.ops-os/<site>``. Docker runs the site, and this command isn't needed once it is up. A
site that sends its data to a hub and one that works alone can be installed this way. A hub can't yet. See
https://areed145.github.io/relay/how-to/install-a-site/.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import functools
import getpass
import hashlib
import io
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
import zoneinfo
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hub as hubs  # noqa: E402
import joining  # noqa: E402
import links  # noqa: E402
import passkeys  # noqa: E402
from links import Failed  # noqa: E402

link_key = __import__("link_key")  # in deploy/nats, which ``links`` puts on the path

RELEASES = os.environ.get("OPS_OS_RELEASES") or "https://github.com/areed145/relay/releases"
GB = 10**9
ADDRESS = re.compile(r"[A-Za-z0-9._-]+(:\d{1,5})?")
ALONE = {"historian", "pager", "people", "timezone", "neighbors"}  # what only a site that works its own alarms has
HUB = {"address", "documents", "model", "sign_in", "joins"}  # and what only a hub has
KNOWN = {"site", "size", "project", "hub", "reads", "lattice", "store", "release", "images"} | ALONE | HUB
Bundle = dict[str, Any]
NAMES = {"pocket-id": "Pocket ID"}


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
    stored: dict[str, Any] = field(default_factory=dict)  # how its readings go into a historian: a route of the influxdb bridge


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
        homeassistant, {"HA_TOKEN": "a long-lived access token from Home Assistant (your profile, Security)"},
        {"match": "ha.*.state.changed", "measurement": "{component}", "ref": "entity_id", "value": "new_state.state",
         "unit": "new_state.attributes.unit_of_measurement", "quality": "quality", "words": {"OB": 0, "OL": 1},
         "values": {"on": 1, "off": 0, "open": 1, "closed": 0, "locked": 1, "unlocked": 0}}),
    "zigbee2mqtt": Reads(
        "Zigbee2MQTT, which will send to this machine", {"z2m": {"max_age": "7d"}},
        [Ask("topic", "Its base topic", "zigbee2mqtt", r"[A-Za-z0-9_-]+")], zigbee2mqtt),
    "opcua": Reads(
        "A control system, over OPC UA. It is only read", {"scada": {"max_age": "30d"}},
        [Ask("address", "Its address, such as opc.tcp://scada:4840", like=r"opc\.tcp://\S+"),
         Ask("under", "The folder its tags are under, such as nsu=urn:field;s=Wells")], opcua,
        stored={"match": "scada.*.tag.changed", "measurement": "{component}", "ref": "tag", "value": "value",
                "unit": "attributes.unit_of_measurement", "quality": "quality"}),
    "weather": Reads(
        "Weather warnings from the US National Weather Service, which then knows the county",
        {"outlook": {"max_age": "7d", "max_bytes": "10MB"}},
        [Ask("county", "The county, such as TXC057", like=r"[A-Z]{2}[CZ]\d{3}")], weather),
}  # fmt: skip

# How a site that works alone reaches its people: the question about where, and the one about each person


@dataclass(frozen=True)
class Pager:
    what: str
    where: Ask
    who: str
    like: str


PAGERS = {
    "homeassistant": Pager(
        "Home Assistant's app, through the Home Assistant at the site",
        Ask("address", "Its address and port", "homeassistant.local:8123", ADDRESS.pattern),
        "the phone's notify service there, such as mobile_app_jos_phone", r"[a-z0-9_]+"),
    "ntfy": Pager(
        "ntfy, an app for notifications",
        Ask("address", "The address of its server", like=r"https?://\S+"),
        "the topic the phone listens to", r"[A-Za-z0-9_-]{1,64}"),
}  # fmt: skip
HA_TOKEN = READS["homeassistant"].secrets
THEIRS = {"HISTORIAN_TOKEN": "a token of the site's InfluxDB that may read and write its bucket"}

SECRETS = {"RELAY_NATS_PASSWORD", "SITE_NATS_PASSWORD", "DEVICES_PASSWORD", "RELAY_TOKEN", "LATTICE_TOKEN",
           "INFLUX_TOKEN", "INFLUX_PASSWORD", "HISTORIAN_TOKEN",
           "DISPATCH_TOKEN", "DISPATCH_SETUP_TOKEN", "SIGINT_API_KEY", "NTFY_TOKEN",
           "SYS_NATS_PASSWORD", "DOSSIER_TOKEN", *hubs.TOKENS, *hubs.MODEL, *passkeys.TOKENS, *passkeys.OWN,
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
    hub, reads, size = said.get("hub"), said.get("reads"), said.get("size")
    if size not in ("relay", "alone", "hub"):
        out.append("size: has to be relay, a site that sends its data to a hub, alone, one that works alone when it is "
                   "cut off, or hub, where the other sites come together")  # fmt: skip
    names = [("site", said.get("site")), ("project", said.get("project"))]
    if size != "hub":
        names.append(("hub.site", hub.get("site") if isinstance(hub, dict) else None))
    else:
        out += [f"{k}: a hub has none, since it is its own" for k in ("hub", "lattice") if k in said]
    for key, value in names:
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
    if size == "hub" and reads == {}:
        pass  # it may have only what the other sites send
    elif not isinstance(reads, dict) or not reads:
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
    if size in ("alone", "hub"):
        out += faults_alone(said)
    else:
        out += [f"{k}: is only for a site of size alone, or a hub" for k in sorted(ALONE & set(said))]
    if size == "hub":
        out += faults_hub(said)
    else:
        out += [f"{k}: is only for a hub" for k in sorted(HUB & set(said))]
    images, run = said.get("images", {}), runs(said)
    if not isinstance(images, dict) or set(images) - set(run) or not all(isinstance(x, str) and x for x in images.values()):
        out.append(f"images: can name an image for each of {', '.join(run)}")
    elif "release" not in said and set(images) != set(run):
        out.append("release: has to name a release, such as 2027.01.05")
    return out


def faults_alone(said: Bundle) -> list[str]:
    out, reads, historian, is_hub = [], said.get("reads"), said.get("historian"), said.get("size") == "hub"
    if "lattice" not in said and not is_hub:
        out.append("lattice: a site that works alone needs the hub's, which says what there is to watch")
    if isinstance(reads, dict) and not is_hub and not any(r in READS and READS[r].stored for r in reads):
        able = ", ".join(r for r in READS if READS[r].stored)
        out.append(f"reads: a site that works alone has to read from one of {able}, or Sigint has nothing to watch there")
    if historian != "own" and not (
        isinstance(historian, dict)
        and set(historian) == {"url", "org", "bucket"}
        and re.fullmatch(r"https?://\S+", str(historian["url"]))
        and all(links.PLAIN.fullmatch(str(historian[k])) for k in ("org", "bucket"))
    ):
        out.append("historian: has to be own, or the url, org and bucket of an InfluxDB at the site")
    pager, people = said.get("pager"), said.get("people")
    kind = next(iter(pager)) if isinstance(pager, dict) and len(pager) == 1 else None
    if kind not in PAGERS or not re.fullmatch(PAGERS[kind].where.like, str(pager[kind])):  # type: ignore[index]
        out.append(f"pager: has to be one of {', '.join(PAGERS)}, with its address")
    elif not isinstance(people, dict) or not people:
        out.append("people: has to name at least one person to page")
    else:
        for p, at in people.items():
            if not links.NAME.fullmatch(str(p)):
                out.append(f"people.{p}: has to be a name in lowercase letters, digits, - and _")
            if not re.fullmatch(PAGERS[kind].like, str(at)):
                out.append(f"people.{p}: has to be {PAGERS[kind].who}")
    ha = reads.get("homeassistant") if isinstance(reads, dict) else None
    if kind == "homeassistant" and isinstance(ha, dict) and pager[kind] != ha.get("address"):  # type: ignore[index]
        out.append("pager.homeassistant: has to be the one that the site reads from, since there is one token")
    out += faults_neighbors(said)
    if said.get("timezone") not in zoneinfo.available_timezones():
        out.append("timezone: has to be a name such as America/Chicago")
    return out


def faults_neighbors(said: Bundle) -> list[str]:
    near, hub = said.get("neighbors", {}), said.get("hub")
    if said.get("size") == "hub":
        return ["neighbors: a hub has none. Its sites can be each other's"] if "neighbors" in said else []
    if not isinstance(near, dict):
        return ["neighbors: has to be a list of sites and their addresses, such as barn: barn-nuc"]
    taken = {links.account(str(x)) for x in (said.get("site"), hub.get("site") if isinstance(hub, dict) else None)}
    out = []
    for name, at in near.items():
        if not links.SITE.fullmatch(str(name)) or name in links.TAKEN:
            out.append(f"neighbors.{name}: has to be the name of a site")
        elif links.account(name) in taken:
            out.append(f"neighbors.{name}: has to be another site than this one, the hub and the other neighbors")
        if not ADDRESS.fullmatch(str(at)):
            out.append(f"neighbors.{name}: has to be its name or address, with :port if it isn't 7422")
        taken.add(links.account(str(name)))
    return out


def faults_hub(said: Bundle) -> list[str]:
    out = []
    if not re.fullmatch(r"https?://[^\s/]+/?", str(said.get("address", ""))):
        out.append("address: has to be where people's phones and browsers reach Conn, such as http://ops-hub:8110")
    if "documents" in said and not re.fullmatch(r"/\S*", str(said["documents"])):
        out.append("documents: has to be a folder on this machine, from /")
    if "model" in said and (isinstance(said["model"], bool) or not isinstance(said["model"], int) or said["model"] < 1):
        out.append("model: has to be the most that Seer's model may cost in a month, in whole dollars")
    people = said.get("people")
    if isinstance(people, dict) and len({hubs.sign_in(str(p)) for p in people}) < len(people):
        out.append("people: two names differ only by - and _")
    return out + passkeys.faults(said) + joining.faults(said)


def alone(bundle: Bundle) -> bool:
    """Whether it has a Sigint and a Dispatch of its own. A hub does too."""
    return bundle["size"] in ("alone", "hub")


def is_hub(bundle: Bundle) -> bool:
    return bool(bundle["size"] == "hub")


def joined_to(site: str) -> list[dict[str, Any]]:
    """The sites that a hub lets in, as ``add-site`` was told."""
    file = place(site) / "sites.json"
    return list(json.loads(file.read_text())) if file.exists() else []


def marked(bundle: Bundle, name: str) -> bool:
    """Whether ``by_badge`` got that far with the sign-in that the site has now."""
    file = place(bundle["site"]) / name
    return "sign_in" in bundle and file.exists() and file.read_text() == passkeys.which(bundle)


LISTED = "badge-has-everybody"  # so that Dispatch can go by its list
OPENED = "pocket-id-has-accounts"  # so that nobody else can take it over, and the network may reach it


def lets_in(site: str) -> list[dict[str, str]]:
    """The neighbors that may ask this site to send a page, as ``add-neighbor`` was told."""
    file = place(site) / "neighbors.json"
    return list(json.loads(file.read_text())) if file.exists() else []


def runs(bundle: Bundle) -> list[str]:
    """What the site has a container of."""
    more = ["sigint", "dispatch", *(["influxdb"] if bundle.get("historian") == "own" else [])]
    size = bundle.get("size")
    return ["relay", "nats", *(more if size in ("alone", "hub") else []), *(hubs.of(bundle) if size == "hub" else []),
            *(passkeys.of(bundle) if size == "hub" and not passkeys.faults(bundle) else [])]


def domains(bundle: Bundle) -> dict[str, dict[str, str]]:
    own = {"sigint": {"max_age": "1825d"}, "work": {"max_age": "1825d"}} if alone(bundle) else {}
    if is_hub(bundle):  # what any site may send it, too
        own |= {"lattice": {"max_age": "90d"}, "control": {"max_age": "1825d"}, "agents": {"max_age": "1825d"}}
        own |= {"records": {"max_age": "1825d"}} if "documents" in bundle else {}
        return {d: keep for r in READS.values() for d, keep in r.domains.items()} | own
    return {d: keep for r in bundle["reads"] for d, keep in READS[r].domains.items()} | own


def near(bundle: Bundle) -> dict[str, str]:
    return {x: at if ":" in at else f"{at}:7422" for x, at in bundle.get("neighbors", {}).items()}


def address(bundle: Bundle) -> str:
    at = str(bundle["hub"]["address"])
    return at if ":" in at else f"{at}:7422"


def needed(bundle: Bundle) -> dict[str, str]:
    """The secrets a person has to give. The others are made here."""
    out = {k: why for r in bundle["reads"] for k, why in READS[r].secrets.items()}
    if alone(bundle):
        out |= (HA_TOKEN if "homeassistant" in bundle["pager"] else {}) | (THEIRS if bundle["historian"] != "own" else {})
    out |= passkeys.given_by_a_person(bundle)
    return out | (hubs.MODEL if "model" in bundle else {})


OF_NATS = {"RELAY_NATS_PASSWORD", "SITE_NATS_PASSWORD", "DEVICES_PASSWORD", link_key.NAME, link_key.READINGS}


def made(bundle: Bundle) -> dict[str, Callable[[], str]]:
    def word() -> str:
        return "p" + secrets.token_hex(24)  # NATS can take one that starts with a digit for a number

    out: dict[str, Callable[[], str]] = dict.fromkeys(["RELAY_NATS_PASSWORD", "SITE_NATS_PASSWORD", "RELAY_TOKEN"], word)
    if "zigbee2mqtt" in bundle["reads"]:
        out["DEVICES_PASSWORD"] = word
    if alone(bundle):
        out |= dict.fromkeys(["DISPATCH_TOKEN", "DISPATCH_SETUP_TOKEN", "SIGINT_API_KEY"], word)
        if bundle["historian"] == "own":
            out |= dict.fromkeys(["INFLUX_TOKEN", "INFLUX_PASSWORD"], word)
    if is_hub(bundle):
        words = [] if "sign_in" in bundle else map(hubs.sign_in, bundle["people"])
        more = ["SYS_NATS_PASSWORD", *hubs.TOKENS, *words, *passkeys.made(bundle)]
        return out | dict.fromkeys([*more, *(["DOSSIER_TOKEN"] if "documents" in bundle else [])], word)
    out |= dict.fromkeys(map(links.seed, near(bundle)), link_key.new)
    return out | {link_key.NAME: link_key.new, link_key.READINGS: link_key.new}


# What runs: three files and the secrets, on this machine only


def place(site: str) -> Path:
    return Path(os.environ.get("OPS_OS_HOME") or Path.home() / ".ops-os") / site


def lattice_of(bundle: Bundle) -> str | None:
    return "http://lattice:8095" if is_hub(bundle) else bundle.get("lattice")


def relay_config(bundle: Bundle, folder: Path) -> dict[str, Any]:
    site, store, bridges = bundle["site"], bundle["store"], []
    for name, said in bundle["reads"].items():
        one: dict[str, Any] = READS[name].bridge(said) | {"name": f"{site}-{name}"}
        scheme = one.pop("entities", None)
        if scheme and lattice_of(bundle):
            one["entities"] = {
                "lattice": lattice_of(bundle),
                "namespace": bundle["project"],
                "ref": f"{site}/{{ref}}",
                "token_env": "LATTICE_TOKEN",
            } | scheme
        bridges.append(one)
    if alone(bundle):
        at = historian(bundle)
        # a hub stores what its sites send, whatever they read from
        routes = [READS[r].stored for r in (READS if is_hub(bundle) else bundle["reads"]) if READS[r].stored]
        bridges.append({"name": "historian", "type": "influxdb", **at, "token_env": token_of(bundle), "routes": routes})
        [(kind, where)] = bundle["pager"].items()
        channel = {"url": where, "token": "${NTFY_TOKEN:-}"}
        if kind == "homeassistant":
            channel = {"url": f"http://{where}", "token_env": "HA_TOKEN"}
        bridges.append({
            "name": "pager", "type": "notify", "channels": {kind: {"type": kind} | channel},
            "people": {p: {kind: to} for p, to in bundle["people"].items()},
            "routes": [{"match": f"work.{site}.page.*", "page": True}],
        } | ({"links": hubs.links(bundle["address"])} if is_hub(bundle) else {})
          | ({"neighbors": list(near(bundle))} if near(bundle) else {})
          | ({"stand_in": True} if not is_hub(bundle) and lets_in(site) else {}))  # fmt: skip
    kinds = ["/etc/relay/kinds", *(["/etc/relay/site/kinds"] if (folder / "kinds").is_dir() else [])]
    others = [x["site"] for x in joined_to(site)]
    top: dict[str, Any] = {"role": "hub", "sites": [site, *others], "readings": ["ha", "z2m", "scada"]}
    if not is_hub(bundle):
        top = {"role": "leaf", "hub_site": bundle["hub"]["site"], "sites": [bundle["hub"]["site"], site]}
    out = {
        "deployment": bundle["project"], "site": site, "namespace": bundle["project"], "service": "relay",
        "nats": {"servers": ["nats://nats:4222"], "user": "relay"},
        "store": "sqlite:////var/lib/relay/relay.db",
        "registry": {"mode": "strict", "paths": kinds},
        "topology": top | {"domains": domains(bundle), "site_buffer": {"max_age": "14d"}},
        "space": {"path": "/var/lib/relay", "min_free": "1GB", "max_store": store},
        "http": {"port": 8096},
        "bridges": bridges,
    }  # fmt: skip
    if is_hub(bundle):
        out["pieces"] = hubs.watched(bundle)
        out |= {"joins": joining.config(bundle, RELEASES)} if "joins" in bundle else {}
    if "scada" in domains(bundle):  # naming one route takes the place of the default
        out["state"] = {"routes": [{"match": "scada.*.tag.changed", "ref": "tag", "value": "value",
                                    "attributes": "attributes", "changed": "changed"},
                                   *([{"match": "ha.*.state.changed"}] if "ha" in domains(bundle) else [])]}  # fmt: skip
    return out


def historian(bundle: Bundle) -> dict[str, str]:
    own = {"url": "http://influxdb:8086", "org": "site", "bucket": "readings"}
    return own if bundle["historian"] == "own" else dict(bundle["historian"])


def token_of(bundle: Bundle) -> str:
    """The name of the historian's token: the one that is made here for the site's own isn't any other InfluxDB's."""
    return "INFLUX_TOKEN" if bundle["historian"] == "own" else "HISTORIAN_TOKEN"


def dispatch_config(bundle: Bundle) -> dict[str, Any]:
    """Who does what comes with the site's setup. This is only where the piece is, and who its hub is."""
    return {
        "site": bundle["site"], "service": "dispatch", "store": "sqlite:////var/lib/dispatch/dispatch.db",
        "nats": {"servers": ["nats://nats:4222"], "user": bundle["site"]},
        "relay": {"enabled": True},
        "http": {"port": 8100, "token": "${DISPATCH_TOKEN}",
                 "callers": [{"name": "service:install", "token": "${DISPATCH_SETUP_TOKEN}", "may": ["setup"]},
                             *([{"name": "agent:seer", "token": "${SEER_DISPATCH_TOKEN}"}] if is_hub(bundle) else [])]},
        "on_call": {"timezone": bundle["timezone"]},
        "paging": {},
        "lattice": {"url": lattice_of(bundle), "namespace": bundle["project"], "token": "${LATTICE_TOKEN}"},
    } | dispatch_around(bundle)  # fmt: skip


def dispatch_around(bundle: Bundle) -> dict[str, Any]:
    if not is_hub(bundle):
        return {"hub": {"site": bundle["hub"]["site"], "roles": ["on-call"]}}
    own: dict[str, Any] = {x["site"]: {} for x in joined_to(bundle["site"]) if x["alone"]}
    who = passkeys.configs(bundle, marked(bundle, LISTED))["dispatch"]
    return {"helm": {"url": "http://helm:8102", "token": "${DISPATCH_HELM_TOKEN}"}} | ({"sites": own} if own else {}) | who


def mark(*texts: str) -> dict[str, str]:
    """A label that changes with a container's files, so that Compose makes the container again when it hasn't got the newest."""
    return {"ops-os.files": hashlib.sha256("\0".join(texts).encode()).hexdigest()[:16]}


def compose(
    bundle: Bundle, images: dict[str, str], folder: Path, nats: str = "", relay: str = "", dispatch: str = "",
    others: dict[str, str] | None = None,
) -> dict[str, Any]:
    def given(*names: str) -> dict[str, str]:
        return {n: f"${{{n}:?}}" for n in names}

    has, kinds = made(bundle), folder / "kinds"
    devices = "DEVICES_PASSWORD" in has
    lattice = {"LATTICE_TOKEN": "${LATTICE_TOKEN:-}"} if lattice_of(bundle) else {}
    more = compose_alone(bundle, images, given, lattice, dispatch) if alone(bundle) else {}
    if is_hub(bundle):
        more |= hubs.containers(bundle, images, given, others or {}, mark)
        more |= passkeys.containers(bundle, images, given, others or {}, mark, marked(bundle, OPENED))
        for x in ("sigint", "dispatch"):  # Relay makes the streams that they listen to (areed145/relay#815)
            more[x]["depends_on"] = {"relay": {"condition": "service_healthy"}}
        more["dispatch"]["ports"] = ["127.0.0.1:8100:8100"]  # people answer in Conn
        more["dispatch"]["environment"] |= given("DISPATCH_HELM_TOKEN", "SEER_DISPATCH_TOKEN",
                                                 *(["DISPATCH_BADGE_TOKEN"] if "sign_in" in bundle else []))
    extra = given(token_of(bundle)) | {"NTFY_TOKEN": "${NTFY_TOKEN:-}"} if alone(bundle) else {}
    return {
        "name": f"ops-os-{bundle['site']}",
        "services": {
            "nats": {
                "image": images["nats"],
                "labels": mark(nats),
                "command": ["-c", "/etc/nats/site.conf"],
                "environment": given(*(x for x in has if x in {*OF_NATS, "SYS_NATS_PASSWORD", *map(links.seed, near(bundle))})),
                "ports": ["127.0.0.1:4222:4222", *(["1883:1883"] if devices else []),
                          *(["7422:7422"] if is_hub(bundle) or alone(bundle) and lets_in(bundle["site"]) else [])],
                "volumes": ["./nats.conf:/etc/nats/site.conf:ro", "nats-data:/data"],
                "restart": "unless-stopped",
            },
            "relay": {
                "image": images["relay"],
                "labels": mark(relay, *(f.read_text() for f in sorted(kinds.glob("**/*")) if f.is_file())),
                "environment": given("RELAY_NATS_PASSWORD", "RELAY_TOKEN",
                                     *(x for x in needed(bundle) if x not in {*hubs.MODEL, *passkeys.given_by_a_person(bundle)}))
                | lattice | extra
                | {"RELAY_CONFIG": "/etc/relay/relay.yaml"},
                "ports": ["127.0.0.1:8096:8096", *([f"{joining.PORT}:{joining.PORT}"] if "joins" in bundle else [])],
                "volumes": ["./relay.yaml:/etc/relay/relay.yaml:ro", "relay-data:/var/lib/relay",
                            *([f"{kinds.resolve()}:/etc/relay/site/kinds:ro"] if kinds.is_dir() else [])],
                "depends_on": ["nats"],
                "restart": "unless-stopped",
            },
            **more,
        },
        "volumes": {"nats-data": {}, "relay-data": {}} | {f"{x}-data": {} for x in more if x != "conn"},
    }  # fmt: skip


def compose_alone(
    bundle: Bundle, images: dict[str, str], given: Callable[..., dict[str, str]], lattice: dict[str, str], dispatch: str
) -> dict[str, Any]:
    site, at, own = bundle["site"], historian(bundle), bundle["historian"] == "own"
    out: dict[str, Any] = {
        "sigint": {
            "image": images["sigint"],
            "command": ["sigint", "serve", "--host", "0.0.0.0", "--port", "8000", "--every", "1min",
                        "--source", f"influx+{at['url']}?org={at['org']}&bucket={at['bucket']}"],
            "environment": given("SIGINT_API_KEY") | lattice | {
                "LATTICE_URL": lattice_of(bundle), "SIGINT_INFLUX_TOKEN": f"${{{token_of(bundle)}:?}}",
                "SIGINT_NATS_USER": site, "SIGINT_NATS_PASSWORD": "${SITE_NATS_PASSWORD:?}",
                "SIGINT_SINKS": f"relay+nats://nats:4222?site={site}"},
            "ports": ["127.0.0.1:8000:8000"],
            "volumes": ["sigint-data:/data"],
            "depends_on": ["nats", *(["influxdb"] if own else [])],
            "restart": "unless-stopped",
        },
        "dispatch": {
            "image": images["dispatch"],
            "labels": mark(dispatch),
            "environment": given("DISPATCH_TOKEN", "DISPATCH_SETUP_TOKEN") | lattice
            | {"DISPATCH_NATS_PASSWORD": "${SITE_NATS_PASSWORD:?}"},
            "ports": ["8100:8100"],
            "volumes": ["./dispatch.yaml:/etc/dispatch/dispatch.yaml:ro", "dispatch-data:/var/lib/dispatch"],
            "depends_on": ["nats"],
            "restart": "unless-stopped",
        },
    }  # fmt: skip
    if own:
        out["influxdb"] = {
            "image": images["influxdb"],
            "environment": {
                "DOCKER_INFLUXDB_INIT_MODE": "setup", "DOCKER_INFLUXDB_INIT_USERNAME": "admin",
                "DOCKER_INFLUXDB_INIT_PASSWORD": "${INFLUX_PASSWORD:?}", "DOCKER_INFLUXDB_INIT_ADMIN_TOKEN": "${INFLUX_TOKEN:?}",
                "DOCKER_INFLUXDB_INIT_ORG": at["org"], "DOCKER_INFLUXDB_INIT_BUCKET": at["bucket"],
                "DOCKER_INFLUXDB_INIT_RETENTION": "400d"},
            "volumes": ["influxdb-data:/var/lib/influxdb2"],
            "healthcheck": {"test": ["CMD", "influx", "ping"], "interval": "5s", "timeout": "5s", "retries": 24},
            "restart": "unless-stopped",
        }  # fmt: skip
    return out


def read_secrets(site: str) -> dict[str, str]:
    file = place(site) / "secrets.env"
    if not file.exists():
        return {}
    pairs = [x.partition("=")[::2] for x in file.read_text().splitlines() if "=" in x and not x.startswith("#")]
    return {k: v.strip("'") for k, v in pairs if v.strip("'")}


HELD: set[str] = set()


@contextlib.contextmanager
def changing(site: str) -> Iterator[None]:
    """One at a time: ``let-in`` adds a site by itself, maybe while a person runs ``up`` or an upgrade."""
    at = place(site)
    if site in HELD or not at.is_dir():  # nothing is installed yet, so nobody else is at it
        yield
        return
    with (at / ".changing").open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"Something else is changing {site} here. This goes on once that is done.", file=sys.stderr, flush=True)
            fcntl.flock(f, fcntl.LOCK_EX)
        HELD.add(site)
        try:
            yield
        finally:
            HELD.discard(site)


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
    if set(bundle.get("images", {})) == set(runs(bundle)):
        return dict(bundle["images"])
    kept = place(bundle["site"]) / "release.json"
    got = json.loads(kept.read_text()) if kept.exists() else {}
    if got.get("release") != bundle["release"]:
        got = fetch(str(bundle["release"]))
    return images_of(got, bundle)


def images_of(got: dict[str, Any], bundle: Bundle) -> dict[str, str]:
    """The same, for a release that is there already."""
    own, run = dict(bundle.get("images", {})), runs(bundle)
    has = {"nats": got["nats"], "influxdb": got.get("influxdb"), "pocket-id": got.get("pocket-id"), **got["pieces"]}
    lacks = [x for x in run if x not in own and not has.get(x)]
    if lacks:
        raise Failed(f"Release {got['release']} has no image of {', '.join(lacks)}. Name a newer one in bundle.yaml.")
    if "joins" in bundle and "relay" not in own and "joins" not in got.get("takes", []):
        raise Failed(f"Release {got['release']} can't take new sites with a code yet, and its Relay wouldn't start. "
                     "Take joins out of bundle.yaml until the site is on a newer one.")  # fmt: skip
    return {x: has[x]["image"] for x in run if x not in own} | own


# The machine


def docker(*args: str, check: bool = True, given: dict[str, str] | None = None, **kw: Any) -> subprocess.CompletedProcess[str]:
    # Compose takes a value from the shell before the one in secrets.env, and a person may well have an HA_TOKEN there
    theirs = (hubs.sign_in(""), "NEIGHBOR_", passkeys.THEIRS, passkeys.PEOPLE)
    env = {k: v for k, v in os.environ.items() if k not in SECRETS and not k.startswith(theirs)} | (given or {})
    line = list(args) if args[0].startswith("/") else ["docker", *args]  # a hub set up by hand may have a script around compose
    try:
        got = subprocess.run(line, capture_output=True, text=True, env=env, **kw)
    except FileNotFoundError:
        raise Failed(f"{line[0]} isn't there.") from None
    if check and got.returncode:
        raise Failed(f"{shlex.join(line[:7])} didn't work:\n{got.stderr.strip()[-1500:]}")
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
    if alone(bundle):
        ports |= {8000: "Sigint", 8100: "Dispatch"}
        ports |= {hubs.PIECES[p][0]: p.capitalize() for p in hubs.of(bundle)} if is_hub(bundle) else {}
        ports |= {passkeys.PIECES[p][0]: NAMES.get(p, p.capitalize()) for p in passkeys.of(bundle)}
        ports |= {7422: "NATS"} if is_hub(bundle) or lets_in(bundle["site"]) else {}
        ports |= {joining.PORT: "Relay"} if "joins" in bundle else {}
        has = int(docker("info", "--format", "{{.MemTotal}}").stdout.strip() or 0)
        if is_hub(bundle) and 0 < has < 7.5 * GB:
            notes.append(f"The machine has {has / GB:.0f} GB of memory. A hub needs about 6: 8 GB is the least to have")
        elif bundle["historian"] == "own" and 0 < has < 3.5 * GB:
            notes.append(
                f"The machine has {has / GB:.0f} GB of memory. InfluxDB alone can take 1.6 GB: 4 GB is the least to have"
            )
    ours = docker("ps", "--format", "{{.Ports}}", "--filter", f"label=com.docker.compose.project=ops-os-{bundle['site']}").stdout
    ports = {p: what for p, what in ports.items() if f":{p}->" not in ours}
    if ports:
        stops += [
            f"Something else on this machine uses port {p}, which {what} needs"
            for p, what in ports.items()
            if answers(f"127.0.0.1:{p}", 1)
        ]
    if not running:
        free, want = shutil.disk_usage(Path.home()).free, int(bundle["store"][:-2]) * GB + GB
        if free < want:
            stops.append(
                f"The disk has {free / GB:.0f} GB free, and {want / GB:.0f} are needed. "
                "Free some, or make store smaller in bundle.yaml"
            )
    if "documents" in bundle and not Path(bundle["documents"]).is_dir():
        stops.append(f"There is no folder {bundle['documents']} for the documents")
    if not is_hub(bundle) and not answers(address(bundle)):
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
    site, hub = bundle["site"], bundle.get("hub", {})
    own = [x for x in runs(bundle) if x in bundle.get("images", {})]
    if alone(bundle):
        [(pager, where)], at = bundle["pager"].items(), historian(bundle)
        does = f"{site} is the hub. Other sites link in to it." if is_hub(bundle) else (
            f"{site} works alone when it is cut off, and shares what it does with {hub['site']}.")
        more = [
            "    Sigint   watches the readings, and raises the alarms",
            f"    Dispatch opens the cases, and decides who is paged ({bundle['timezone']})",
            "    InfluxDB keeps 400 days of readings" if bundle["historian"] == "own"
            else f"  Uses       the InfluxDB at {at['url']}, bucket {at['bucket']}",
            f"  Pages      {', '.join(bundle['people'])}, by {PAGERS[pager].what.split(',')[0]} at {where}",
            *([f"  Neighbors  {', '.join(near(bundle))}: asked to send a page that this site can't"] if near(bundle) else []),
            "  Setup      " + ("site.yaml in this folder, sent to Sigint and Dispatch here" if (folder / "site.yaml").exists()
                               else f"none yet: no alarm goes off until {folder / 'site.yaml'} is there"),
        ]  # fmt: skip
        if is_hub(bundle):
            does_what = {p: what for p, (_, what) in hubs.PIECES.items() if p in hubs.of(bundle)}
            if "model" in bundle:
                does_what["seer"] = f"answers questions with a model, for at most ${bundle['model']} a month, and keeps lessons"
            does_what |= {p: what for p, (_, what) in passkeys.PIECES.items() if p in passkeys.of(bundle)}
            more = [f"    {NAMES.get(p, p.capitalize()):<9} {what}" for p, what in does_what.items()] + more
            if "sign_in" in bundle:
                stays = "" if passkeys.own(bundle) else ", which stays as it is"
                more.append(f"  Sign-in    at {passkeys.address(bundle)}{stays}")
    else:
        does = f"{site} sends its data to {hub['site']}."
        more = [f"  Doesn't run here: no alarm goes off and nobody is paged from {site} while its link to {hub['site']} is down"]
    lines = [
        f"\n{does}",
        "",
        "  Runs here",
        f"    Relay    reads from {', '.join(READS[r].what.split(',')[0] for r in bundle['reads']) or 'nothing here'}",
        f"    NATS     keeps messages, up to {bundle['store']}, and takes in those of other sites" if is_hub(bundle) else
        f"    NATS     keeps 14 days of messages, up to {bundle['store']}, and sends them to {address(bundle)}",
        *more,
        "",
        f"  Release    {bundle.get('release', 'none')}"
        + (f", but {' and '.join(own)} from bundle.yaml, which wasn't tested with it" if own else ""),
        *(f"    {k:<8} {v}" for k, v in images.items()),
        f"  Writes     {folder / 'bundle.yaml'}",
        f"             {place(site)}, with the secrets",
    ]
    if "zigbee2mqtt" in bundle["reads"]:
        lines.append("  Opens      port 1883 to the local network, for Zigbee2MQTT")
    if is_hub(bundle):
        lines.append("  Opens      to the network: 8110, where people open Conn; 7422, where sites link in; and 8095, "
                     "where they\n             ask Lattice")  # fmt: skip
        if "sign_in" in bundle:
            port = "1411, where people sign in" if passkeys.own(bundle) else "8112, where your sign-in tells Badge who there is"
            lines.append(f"             And {port}")
        if "joins" in bundle:
            lines += [f"             And {joining.PORT}, where a new machine asks to join with a code",
                      "  Service    lets a new site in after your yes. It runs on this machine, outside Docker"]  # fmt: skip
    elif alone(bundle):
        lines.append("  Opens      port 8100 to the local network, where people answer cases while the site is cut off")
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


def questions(folder: Path, was: Bundle, told: Bundle | None = None) -> Bundle:
    """``told`` is what a hub said that this site joins, which nobody has to answer then."""
    size = ask_size(hub=told is None)
    hub, name = was.get("hub", {}), links.NAME.pattern
    guess = folder.resolve().name.lower()
    guess = was.get("site") or (guess if links.SITE.fullmatch(guess) else "")
    site = told["site"] if told else ask("\nThis site's name", guess, links.SITE.pattern)
    out: Bundle = {"site": site, "size": size}
    if told:
        out["hub"] = told["hub"]
    elif size != "hub":
        its_name = ask("The hub's name", hub.get("site", ""), name)
        at = ask("Its address, as this machine reaches it", hub.get("address", ""), ADDRESS.pattern)
        out["hub"] = {"site": its_name, "address": at}
    out["project"] = told["project"] if told else ask(
        "The project this site is part of (its namespace in Lattice)", was.get("project", "home"), name)  # fmt: skip
    names = list(READS)
    before = ",".join(str(names.index(r) + 1) for r in was.get("reads", {}) if r in names)
    picked: list[str] = []
    while not picked:
        nothing = ["Nothing here: only what other sites send"] if size == "hub" else []
        said = choose("What does it read from? Name all.", [*(READS[r].what for r in names), *nothing], before)
        numbers = [int(x) for x in re.findall(r"\d+", said)]
        if nothing and numbers == [len(names) + 1]:
            break
        picked = [names[n - 1] for n in dict.fromkeys(numbers)] if numbers and all(1 <= n <= len(names) for n in numbers) else []
    out["reads"] = {}
    for r in picked:
        had = was.get("reads", {}).get(r) or {}
        print(f"\n{READS[r].what.split(',')[0]}")
        out["reads"][r] = {a.key: ask(f"  {a.question}", had.get(a.key, a.default), a.like) for a in READS[r].asks}
    or_none = size == "relay"
    lattice = told["lattice"] if told else "none" if size == "hub" else ask(
        "\nThe address of the hub's Lattice, which names what readings are about" + (", or none" if or_none else ""),
        was.get("lattice", "none" if or_none else ""),
        r"none|https?://\S+" if or_none else r"https?://\S+",
    )
    if lattice != "none":
        out["lattice"] = lattice
    if size != "relay":
        out |= questions_alone(was, out["reads"])
    if size == "hub":
        out |= questions_hub(was, list(out["people"]))
    elif size == "alone":
        out |= questions_neighbors(was)
    free = shutil.disk_usage(Path.home()).free // GB
    out["store"] = was.get("store", f"{max(1, min(10, free // 2))}GB")
    return out


def questions_alone(was: Bundle, reads: dict[str, Any]) -> Bundle:
    out: Bundle = {}
    had = was.get("historian", "own")
    known = had if isinstance(had, dict) else {}
    at = ask("\nReadings are kept at the site. The address of an InfluxDB that is there already, or own for one of its own",
             known.get("url", "own"), r"own|https?://\S+")  # fmt: skip
    out["historian"] = "own" if at == "own" else {
        "url": at, "org": ask("  Its organization", known.get("org", ""), links.PLAIN.pattern),
        "bucket": ask("  The bucket for readings", known.get("bucket", ""), links.PLAIN.pattern)}  # fmt: skip
    names, before = list(PAGERS), next(iter(was.get("pager", {})), "")
    said = ""
    while said not in [str(i) for i in range(1, len(names) + 1)]:
        said = choose("How are people paged from here?", [PAGERS[k].what for k in names],
                      str(names.index(before) + 1) if before in names else "").strip()  # fmt: skip
    kind = names[int(said) - 1]
    where = PAGERS[kind].where
    if kind == "homeassistant" and "homeassistant" in reads:
        out["pager"] = {kind: reads["homeassistant"]["address"]}
    else:
        out["pager"] = {kind: ask(f"  {where.question}", was.get("pager", {}).get(kind, where.default), where.like)}
    people = was.get("people", {}) if kind == before else {}
    who = ask("Who? Their names, with commas between", ",".join(people), r"[a-z0-9_-]+( *, *[a-z0-9_-]+)*")
    out["people"] = {p: ask(f"  {p}: {PAGERS[kind].who}", people.get(p, ""), PAGERS[kind].like) for p in re.split(r" *, *", who)}
    zones, was_zone = zoneinfo.available_timezones(), was.get("timezone", "America/Chicago")
    while (zone := ask("The time zone people work in", was_zone)) not in zones:
        print("  That isn't one that is known. It looks like America/Chicago.")
    return out | {"timezone": zone}


def questions_neighbors(was: Bundle) -> Bundle:
    had = was.get("neighbors", {})
    one = rf"{links.SITE.pattern}={ADDRESS.pattern}"
    said = ask("\nSites nearby that also work alone can send a page that this one can't, such as when its internet is down. "
               "Their names and addresses, such as barn=barn-nuc,mill=10.0.0.7, or none",
               ",".join(f"{k}={v}" for k, v in had.items()) or "none", rf"none|{one}( *, *{one})*")  # fmt: skip
    return {} if said == "none" else {"neighbors": dict(x.split("=") for x in re.split(r" *, *", said))}


def questions_hub(was: Bundle, people: list[str]) -> Bundle:
    out: Bundle = {"address": ask("\nWhere will phones and browsers reach Conn? This machine's name or address, or a proxy's",
                                  was.get("address", f"http://{socket.gethostname()}:8110"), r"https?://[^\s/]+/?")}  # fmt: skip
    documents = ask("A folder on this machine with documents to read, such as manuals and drawings, or none",
                    was.get("documents", "none"), r"none|/\S*")  # fmt: skip
    if documents != "none":
        out["documents"] = documents
    out |= passkeys.question(was | out, ask, choose)
    out |= joining.question(was, people, ask, choose)
    model = ask("Seer can answer questions with a model of Anthropic's, which costs money and is told about the site. "
                "The most it may cost in a month, in dollars, or none",
                str(was.get("model", "none")), r"none|[1-9]\d*")  # fmt: skip
    return out if model == "none" else out | {"model": int(model)}


def ask_size(hub: bool = True) -> str:
    sizes = ["relay", "alone", "hub"] if hub else ["relay", "alone"]
    while True:
        said = choose("What is this site for?", [
            "It sends its data to a hub, which watches it. Its problems can wait while the link is down",
            "It works alone when it is cut off: its own alarms, cases and pages",
            "It is the hub, where the other sites come together",
        ][:len(sizes)])  # fmt: skip
        if said.strip() in ("1", "2", "3")[: len(sizes)]:
            return sizes[int(said) - 1]


def setup(folder: Path, told: Bundle | None = None, then: Callable[[Bundle, dict[str, str]], None] | None = None) -> None:
    file = folder / "bundle.yaml"
    try:
        was = yaml.safe_load(file.read_text()) if file.exists() else {}
    except yaml.YAMLError as e:
        raise Failed(f"{file} can't be read: {e}\nPut it right, or take it away to start over.") from None
    was = {k: v for k, v in was.items() if v is not None} if isinstance(was, dict) else {}
    for part in ("hub", "reads", "images", "pager", "people", "neighbors"):
        if not isinstance(was.get(part, {}), dict):
            raise Failed(f"{part} in {file} isn't a list of settings. Put it right, or take it out to be asked again.")
    bundle = questions(folder, was, told)
    if was and was.get("site") not in (None, bundle["site"]):
        raise Failed(f"{file} is about {was['site']}. Give {bundle['site']} a folder of its own. Nothing was changed.")
    bundle |= {k: was[k] for k in ("release", "images") if k in was}
    bundle |= {"release": told["release"]} if told and "release" in told and "release" not in bundle else {}
    if "release" not in bundle and set(bundle.get("images", {})) != set(runs(bundle)):
        bundle["release"] = fetch("latest")["release"]
    wrong = faults(bundle)
    if wrong:
        raise Failed("\n".join(["That can't be installed, and nothing was changed:", *(f"- {x}" for x in wrong)]))
    no_way_back(bundle)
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
    up(folder, then)


def no_way_back(bundle: Bundle) -> None:
    """A site that stops working alone has to be taken over by its hub first, or nobody works its alarms."""
    made_for = place(bundle["site"]) / "dispatch.yaml"
    if not is_hub(bundle) and (place(bundle["site"]) / "conn.yaml").exists():
        raise Failed(f"{bundle['site']} is the hub now, and other sites may link in to it. Make another machine the hub first. "
                     "Nothing was changed.")  # fmt: skip
    if not alone(bundle) and made_for.exists():
        raise Failed(f"{bundle['site']} works alone now. As a feeder it would have no Sigint and no Dispatch, and its hub "
                     "doesn't work "
                     "its alarms until it is told to.\nFollow this first: "
                     "https://areed145.github.io/relay/how-to/a-site-that-works-alone/#go-back\n"
                     f"Then take {made_for} away, and run this again. Nothing was changed.")  # fmt: skip


def keep(bundle: Bundle, have: dict[str, str]) -> None:
    """Writes the secrets, and makes those that only this site uses. One that is there is never made again."""
    at = place(bundle["site"])
    at.mkdir(parents=True, exist_ok=True)
    at.chmod(0o700)
    new = {k: make() for k, make in made(bundle).items() if not have.get(k)}
    if new or have != read_secrets(bundle["site"]):
        write_secrets(bundle["site"], have | new)


def up(folder: Path, then: Callable[[Bundle, dict[str, str]], None] | None = None) -> None:
    """``then`` has the hub let the site in, in place of a line to run there."""
    with changing(read(folder)["site"]):
        wrong = bring_up(folder, line=then is None)
    bundle = read(folder)
    if then:
        then(bundle, read_secrets(bundle["site"]))
    if wrong:
        raise Failed(f"{bundle['site']} runs, but how people sign in isn't finished:\n{wrong}\n"
                     f"Put it right, and then: {me()} up {folder}")  # fmt: skip


def bring_up(folder: Path, line: bool) -> str:
    """Gives what keeps people from signing in, if anything does."""
    bundle = read(folder)
    site, at = bundle["site"], place(bundle["site"])
    no_way_back(bundle)
    settled(at, folder, up_will_do=True)
    stops, notes = machine(bundle)
    have = read_secrets(site)
    stops += [f"{k} isn't in {at / 'secrets.env'}: {why}" for k, why in missing(bundle, have).items()]
    if stops:
        raise Failed("\n".join(["Not started:", *(f"- {x}" for x in stops)]))
    if marked(bundle, OPENED) and docker("volume", "inspect", f"ops-os-{site}_pocket-id-data", check=False).returncode:
        (at / OPENED).unlink()  # a new one comes, without accounts
    images = start(bundle, folder, in_turn=state(at) == "upgrade")
    who, wrong = [], ""
    if "sign_in" in bundle:
        try:
            who, done = by_badge(bundle, folder)
        except Failed as e:  # said at the end: alarms don't wait for it
            wrong, done = str(e), []
        for name in done:
            write(at / name, passkeys.which(bundle))
        if done:
            start(bundle, folder)
        if why := finds(bundle):
            who.append(f"Nobody can sign in yet: {why}")
    finished(at)
    print(f"{site} is running.")
    for n in notes:
        print(f"- {n}")
    for x in who:
        print(f"- {x}")
    if is_hub(bundle) and "sign_in" not in bundle:
        who = ", ".join(f"{p} with {hubs.sign_in(p)}" for p in bundle["people"])
        conn = bundle["address"].rstrip("/")
        print(f"- People open Conn at {conn}/m/ on a phone and {conn}/web elsewhere. It asks each for a word that is theirs "
              f"alone: {who}. The words are in {at / 'secrets.env'}")  # fmt: skip
    elif is_hub(bundle):
        conn = bundle["address"].rstrip("/")
        print(f"- People open Conn at {conn}/m/ on a phone and {conn}/web elsewhere, and sign in at {passkeys.address(bundle)}")
    else:
        if line:
            joined(bundle, read_secrets(site))
        neighborly(bundle, read_secrets(site))
    if alone(bundle):
        tell(bundle, folder, images["relay"])
    if is_hub(bundle):
        todo = joining.keep_running(site, Path(__file__).resolve(), folder.resolve(), at.parent.resolve(), "joins" in bundle)
        if todo or "joins" in bundle:
            print(f"- {todo or f'New sites can join. For the line to run at one: {me()} new-site {folder} <its name>'}")
    return wrong


def by_badge(bundle: Bundle, folder: Path) -> tuple[list[str], list[str]]:
    """Has Badge know the site's people. Says what is left to do, and which marks the site gets for what is done now."""
    site, at = bundle["site"], place(bundle["site"])
    have, out, own, had = read_secrets(site), [], passkeys.own(bundle), marked(bundle, LISTED)
    got = []
    if own:
        out = passkeys.prepare(bundle, have)
        out.append(f"The link for somebody's first passkey: {me()} invite {folder} {next(iter(bundle['people']))}")
        got = [] if marked(bundle, OPENED) else [OPENED]
    lacks = passkeys.arrived(bundle, have, 30 if own and not had else 0)
    if not lacks and not had:
        got.append(LISTED)
    if lacks and had:
        out.append(f"{', '.join(lacks)} is switched off in Badge, or not in it, and gets no work and no pages")
    elif lacks and own:
        out.append(f"Badge doesn't have {', '.join(lacks)}, so Dispatch goes by this site's setup alone. Is their account off at "
                   f"{passkeys.address(bundle)}? Put that right, and then: {me()} up {folder}")  # fmt: skip
    elif lacks:
        out.append(f"Badge doesn't know {', '.join(lacks)} yet, so Dispatch goes by this site's setup alone. Have your sign-in "
                   f"send its people to http://<this machine>:8112/scim/v2, with {passkeys.people(bundle)} from "
                   f"{at / 'secrets.env'}, and then: {me()} up {folder}")  # fmt: skip
    return out, got


FINDS = """
import json, sys, urllib.request
try:
    at = json.load(urllib.request.urlopen(sys.argv[1].rstrip("/") + "/.well-known/openid-configuration", timeout=10))
    assert at["issuer"].rstrip("/") == sys.argv[1].rstrip("/"), "it says that it is " + at["issuer"]
except Exception as e:
    print(e)
"""


def finds(bundle: Bundle) -> str:
    """Why Conn can't ask the sign-in, by the address that browsers use too. Nothing if it can."""
    at = passkeys.address(bundle)
    got = docker(*of_site(bundle["site"]), "exec", "-T", "conn", "python", "-c", FINDS, at, check=False)
    why = (got.stdout.strip() or got.stderr.strip()[-300:]) if got.returncode or got.stdout.strip() else ""
    leads = ". It has to lead to port 1411 of this machine, with HTTPS in front" if passkeys.own(bundle) else ""
    return f"Conn can't reach {at} ({why}){leads}" if why else ""


def start(bundle: Bundle, folder: Path, in_turn: bool = False, first: Callable[[], None] | None = None) -> dict[str, str]:
    """Makes the site's files from its bundle, and has its pieces run on them. One that does already goes on. ``in_turn``
    has each wait for the one before, and stops at the first that isn't ready. ``first`` comes before any of them starts."""
    site, at = bundle["site"], place(bundle["site"])
    have, images = read_secrets(site), find_images(bundle)
    pull(images)
    keep(bundle, have)
    if set(bundle.get("images", {})) != set(runs(bundle)):
        kept = at / "release.json"
        if not kept.exists() or json.loads(kept.read_text()).get("release") != bundle["release"]:
            write(kept, json.dumps(fetch(str(bundle["release"])), indent=2))
    topics = [r["topic"] for k, r in bundle["reads"].items() if k == "zigbee2mqtt"]
    head = "# Made from bundle.yaml by ops_os.py. A change here is lost the next time.\n"
    store = bundle["store"].replace("GB", "G")
    nats = head + (links.hub(site, store, topics, joined_to(site)) if is_hub(bundle) else
                   links.with_neighbors(links.leaf(site, address(bundle), store, topics), site, near(bundle),
                                        lets_in(site) if alone(bundle) else []))  # fmt: skip
    relay = head + yaml.safe_dump(relay_config(bundle, folder), sort_keys=False)
    dispatch = head + yaml.safe_dump(dispatch_config(bundle), sort_keys=False) if alone(bundle) else ""
    others = {p: head + yaml.safe_dump(x, sort_keys=False) for p, x in hubs.configs(bundle).items()} if is_hub(bundle) else {}
    for p, text in others.items():
        write(at / f"{p}.yaml", text)
    write(at / "nats.conf", nats)
    write(at / "relay.yaml", relay)
    write(at / "compose.yaml", head + yaml.safe_dump(compose(bundle, images, folder, nats, relay, dispatch, others),
                                                 sort_keys=False))  # fmt: skip
    if alone(bundle):
        write(at / "dispatch.yaml", dispatch)
    if alone(bundle) and not is_hub(bundle):
        write(at / "site-folder", str(folder.resolve()))  # by which ``add-neighbor`` finds it
    if is_hub(bundle):
        write(at / "folder", str(folder.resolve()))  # by which ``add-site`` finds it
        tried(of_site(site), "/etc/nats/site.conf")
    if first:
        first()
    for x in [x for x in IN_TURN if x in images] if in_turn else []:
        print(f"Starting {x}", flush=True)
        docker(*of_site(site), "up", "-d", "--no-deps", x)
        if not comes_up(site, x):
            end = docker(*of_site(site), "logs", "--no-log-prefix", "--tail", "15", x, check=False)
            raise Failed(f"{x} isn't ready on {images[x]}. The end of its log:\n{end.stdout}{end.stderr}")
    print("Starting", flush=True)
    wait = () if in_turn else ("--wait", "--wait-timeout", "240")  # in turn, each has answered by now
    started = docker(*of_site(site), "up", "-d", "--remove-orphans", *wait, check=False)
    if started.returncode:
        logs = docker(*of_site(site), "logs", "--no-log-prefix", "--tail", "15", check=False).stdout
        raise Failed(
            f"{site} didn't start:\n{started.stderr.strip()[-500:]}\n\n{logs}\nPut it right, and then: {me()} up {folder}"
        )
    return images


def comes_up(site: str, piece: str, within: float = 180) -> bool:
    """Whether a piece answers its own health check. This asks each second, and Docker only every 30."""
    until, box = time.monotonic() + within, docker(*of_site(site), "ps", "-aq", piece).stdout.strip()
    had = json.loads(docker("inspect", box).stdout)[0]["RestartCount"]  # NATS may have run on, for months
    while time.monotonic() < until:
        time.sleep(1)
        got = json.loads(docker("inspect", box).stdout)[0]
        if got["RestartCount"] >= had + 3:
            return False
        test = (got["Config"].get("Healthcheck") or {}).get("Test") or ["CMD-SHELL", "true"]
        words = ["sh", "-c", test[1]] if test[0] == "CMD-SHELL" else test[1:]
        if got["State"]["Running"] and not docker("exec", box, *words, check=False).returncode:
            return True
    return False


def pull(images: dict[str, str]) -> None:
    for image in images.values():
        if docker("image", "inspect", image, check=False).returncode:
            print(f"Fetching {image}", flush=True)
            got = docker("pull", image, check=False)
            if got.returncode:
                hint = "\nIf it is private, sign in first: docker login ghcr.io" if image.startswith("ghcr.io/") else ""
                raise Failed(f"Couldn't fetch {image}: {got.stderr.strip()[-500:]}{hint}")


# From one release to the next, and back

# The order in which pieces go to a new release: who the others listen to first
IN_TURN = ("nats", "influxdb", "relay", "lattice", "dispatch", "sigint", "helm", "seer", "dossier", "pocket-id",
           "badge", "conn")  # fmt: skip
GOES_ON = ("nats", "influxdb", "conn")  # messages and readings aren't taken back, and Conn has no store
COPY = "find /to -mindepth 1 -delete && cp -a /from/. /to/"
WHOLE = ".ops-os-whole"  # a file that a copy gets once all of it is there


def number(release: str) -> tuple[int, ...]:
    return tuple(int(x) for x in release.split("."))


def stores(bundle: Bundle) -> dict[str, str]:
    """The volume of each piece whose store an upgrade may change, and the one its copy goes in."""
    names = {x: f"ops-os-{bundle['site']}_{x}-data" for x in runs(bundle) if x not in GOES_ON}
    return {v: f"{v}-before" for v in names.values()}


def copy(image: str, pairs: dict[str, str], back: bool = False) -> None:
    name = f"{next(iter(pairs)).split('_')[0]}-copy"  # one that outlived a tool that was killed has to go first
    for a, b in pairs.items():
        docker("rm", "-f", name, check=False)
        docker("volume", "create", b)
        words = f"{COPY} && sync && touch /to/{WHOLE} && sync"
        if back:
            words = f"test -f /from/{WHOLE} && {COPY} && rm /to/{WHOLE} && sync"
        try:
            docker("run", "--rm", "--name", name, "--network", "none", "--user", "0", "-v", f"{a}:/from:ro", "-v", f"{b}:/to",
                   "--entrypoint", "sh", image, "-c", words)  # fmt: skip
        except BaseException:
            docker("rm", "-f", name, check=False)
            raise


def whole(image: str, copies: list[str]) -> None:
    """Stops unless every copy is there. Docker would make one that is gone, and empty, and that would be put back."""
    at = [x for i, v in enumerate(copies) for x in ("-v", f"{v}:/v/{i}:ro")]
    test = " && ".join(f"test -f /v/{i}/{WHOLE}" for i in range(len(copies)))
    if docker("volume", "inspect", *copies, check=False).returncode or docker(
        "run", "--rm", "--network", "none", "--user", "0", *at, "--entrypoint", "sh", image, "-c", test, check=False
    ).returncode:
        raise Failed("The copies of the stores aren't all there any more, so it can't go back. Nothing was changed.\n"
                     "A backup is another way: https://areed145.github.io/relay/how-to/rebuild-from-a-backup/")  # fmt: skip


def room(image: str, pairs: dict[str, str]) -> None:
    """Stops when the copies wouldn't fit."""
    at = [x for i, v in enumerate(pairs) for x in ("-v", f"{v}:/v/{i}:ro")]
    sizes = docker("run", "--rm", "--network", "none", "--user", "0", *at, "--entrypoint", "sh", image, "-c",
                   "du -sk /v | cut -f1; df -Pk /v | tail -1 | awk '{print $4}'").stdout.split()  # fmt: skip
    need, free = (int(x) * 1024 for x in sizes)
    if free < need + GB:
        raise Failed(f"The copies of the stores need {need / GB:.1f} GB and the disk has {free / GB:.1f}. Free some first. "
                     "Nothing was changed.")  # fmt: skip


def naming(folder: Path, release: str) -> str:
    """The words of bundle.yaml with another release in them, and nothing else changed."""
    file = folder / "bundle.yaml"
    new, n = re.subn(r"(?m)^(release:\s*)[^\s#]+", rf"\g<1>{release}", file.read_text())
    if n != 1 or not os.access(folder, os.W_OK):
        raise Failed(f"{file} has to have one line that starts with release:, and be yours to change. Nothing was done.")
    return new


def name_release(folder: Path, release: str) -> None:
    file = folder / "bundle.yaml"
    write(file, naming(folder, release), file.stat().st_mode & 0o777)


def upgrade(folder: Path, to: str, yes: bool) -> None:
    bundle = read(folder)
    site, at = bundle["site"], place(bundle["site"])
    if "release" not in bundle or set(bundle.get("images", {})) == set(runs(bundle)):
        raise Failed("This site runs on the images in bundle.yaml, and on no release. Change them there, and then: up")
    if not (at / "compose.yaml").exists():
        raise Failed(f"{site} isn't installed here. Start it with: {me()} up {folder}")
    before = at / "before.json"
    settled(at, folder)
    was, had = str(bundle["release"]), json.loads((at / "release.json").read_text())
    if had["release"] != was:
        raise Failed(f"bundle.yaml names {was}, and {site} runs on {had['release']}. Write {had['release']} there again, and "
                     "then upgrade. Or run up, which goes to the one you wrote without a copy to go back to.")  # fmt: skip
    new = fetch(to)
    now = str(new["release"])
    if was == now:
        print(f"{site} is on {now} already. Nothing was changed.")
        return
    if number(now) < number(was):
        raise Failed(f"{now} is older than {was}. To undo the last upgrade: {me()} rollback {folder}")
    running = images_of(had, bundle)
    stops, _ = machine(bundle)
    if stops:
        raise Failed("\n".join(["Not upgraded, and nothing was changed:", *(f"- {x}" for x in stops)]))
    news = {k: v for k, v in images_of(new, bundle).items() if v != running[k]}
    naming(folder, now)
    print(f"{site} goes from {was} to {now}, which changes {', '.join(news) or 'no piece'}.\n"
          "Its pieces stop while their stores are copied, and then start one after the other.\n"
          "NATS keeps what is said meanwhile. The copy of the upgrade before this one goes.")  # fmt: skip
    if not yes and input("Go on? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    pull(news)
    pairs = stores(bundle)
    room(running["relay"], pairs)
    stop_on_signals()
    kept = {"release": was, "file": had, "stores": pairs, "ran": list(running), "images": bundle.get("images", {})}
    try:
        before.unlink(missing_ok=True)
        docker(*of_site(site), "stop", *(x for x in running if x not in GOES_ON))
        print("Copying the stores", flush=True)
        copy(running["relay"], pairs)
        write(before, json.dumps(kept | {"at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}, indent=1))
    except (Failed, OSError, KeyboardInterrupt) as e:
        why = str(e) or "stopped"
        try:
            undisturbed(bundle, folder)
        except (Failed, OSError) as also:
            raise Failed(f"It stopped before anything was upgraded: {why}\n{site} DOESN'T RUN on {was} either: {also}\n"
                         f"Put it right, and then: {me()} up {folder}") from None  # fmt: skip
        raise Failed(f"It stopped before anything was upgraded, and {site} runs on {was} as before: {why}") from None
    try:
        write(at / "release.json", json.dumps(new, indent=2))
        name_release(folder, now)
        images = start(read(folder), folder, in_turn=True)
    except (Failed, OSError, KeyboardInterrupt) as e:
        raise Failed(f"{str(e) or 'Stopped.'}\n\n{site} is between {was} and {now}. Go back with: {me()} rollback {folder}\n"
                     f"Or put it right, and then: {me()} up {folder}") from None  # fmt: skip
    finished(at)
    print(f"{site} runs on {now}. To go back to {was}: {me()} rollback {folder}\n"
          "Do that soon if you have to, since what people do from now on is then lost.")  # fmt: skip
    if alone(bundle):
        tell(bundle, folder, images["relay"])


def state(at: Path) -> str:
    """Of the last upgrade: done, or the step that it or its rollback stopped in. Empty without one."""
    file = at / "before.json"
    return json.loads(file.read_text()).get("state", "upgrade") if file.exists() else ""


def settled(at: Path, folder: Path, up_will_do: bool = False) -> None:
    """Stops while the stores are between two releases."""
    if state(at) == "rollback":
        raise Failed(f"A rollback didn't finish, and the stores are between two releases. First: {me()} rollback {folder}")
    if state(at) == "upgrade" and not up_will_do:
        raise Failed(f"The last upgrade didn't finish, and the way back from it is still wanted. First either of these:\n"
                     f"  {me()} rollback {folder}\n  {me()} up {folder}")  # fmt: skip


def finished(at: Path) -> None:
    """Every piece runs, so the next upgrade may have the place of this one's copies."""
    if (file := at / "before.json").exists():
        write(file, json.dumps(json.loads(file.read_text()) | {"state": "done"}, indent=1))


def undisturbed(bundle: Bundle, folder: Path) -> None:
    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, signal.SIG_IGN)
    with contextlib.redirect_stdout(io.StringIO()):  # the terminal may be gone, and then a print fails
        start(bundle, folder)


def rollback(folder: Path, yes: bool, by: str | None = None) -> None:
    bundle = read(folder)
    site, at = bundle["site"], place(bundle["site"])
    before = at / "before.json"
    if not before.exists():
        raise Failed(f"There is no upgrade of {site} to undo. Nothing was changed.")
    kept = json.loads(before.read_text())
    was, own = kept["release"], bundle.get("images", {})
    if other := [x for x in kept["ran"] if own.get(x) != kept["images"].get(x)]:
        raise Failed(f"images in bundle.yaml has changed for {', '.join(other)} since the upgrade. It was "
                     f"{kept['images'] or 'empty'}. Put that back first. Nothing was changed.")  # fmt: skip
    images = images_of(kept["file"], bundle | {"release": was})
    naming(folder, was)
    holds_commands = "helm" in images
    if holds_commands:
        by = by or (next(iter(bundle["people"])) if len(bundle["people"]) == 1 else None)
        if by not in bundle["people"]:
            raise Failed(f"Helm holds every command afterwards, in somebody's name. Say whose: --by {'|'.join(bundle['people'])}")
    since = dt.datetime.fromisoformat(kept["at"])
    print(f"{site} goes back to {was}, with its stores as they were on {since.astimezone():%b %d, %Y, %H:%M %Z}.\n"
          "What people and pieces did since is lost there: cases, answers, settings, commands and new ids.\n"
          "Readings and messages stay, and a piece doesn't hear again what it had already heard.")  # fmt: skip
    if holds_commands:
        print(f"Helm forgets the commands that ran since, so it holds every command, in {by}'s name, until somebody lifts it.")
    if not yes and input("Go on? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    pull(images)
    whole(images["relay"], list(kept["stores"].values()))
    if holds_commands and docker("run", "--rm", "--network", "none", "--entrypoint", "helm", images["helm"], "hold-all", "--help",
                                 check=False).returncode:  # fmt: skip
        raise Failed(f"The Helm of {was} can't hold its commands, so some might run a second time. Nothing was changed.")

    def careful() -> None:
        if holds_commands:
            why = f"Went back to {was}. Helm doesn't know what ran since {since:%Y-%m-%d %H:%M} UTC"
            docker(*of_site(site), "run", "--rm", "-T", "--no-deps", "helm", "helm", "hold-all", "--by", str(by), "--reason", why)
        if "dispatch" in images:
            quiet(site)

    stop_on_signals()
    try:
        write(before, json.dumps(kept | {"state": "rollback"}, indent=1))
        docker(*of_site(site), "stop", *(x for x in images if x not in GOES_ON))
        print("Putting the stores back", flush=True)
        copy(images["relay"], {b: a for a, b in kept["stores"].items()}, back=True)
        write(at / "release.json", json.dumps(kept["file"], indent=2))
        name_release(folder, was)
        start(read(folder), folder, in_turn=True, first=careful)
    except (Failed, OSError, KeyboardInterrupt) as e:
        raise Failed(f"{str(e) or 'Stopped.'}\n\n{site} isn't back yet, and not all of it runs. The copies are still there. "
                     f"Again: {me()} rollback {folder}") from None  # fmt: skip
    before.unlink()
    print(f"{site} runs on {was} again.")
    if holds_commands:
        print("Look at the equipment, and then lift the hold in Conn or in Helm's console.")


def quiet(site: str) -> None:
    """Dispatch pages nobody for an hour about what they may have answered since its store was copied."""
    now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    words = ("run", "--rm", "-T", "--no-deps", "dispatch", "dispatch", "rebuilt", "--stopped", now)
    got = docker(*of_site(site), *words, check=False)
    print("Dispatch pages nobody for an hour about what began before now" if not got.returncode else
          "This Dispatch is too old to know that it went back, so it may page again about what people have answered")  # fmt: skip


def tell(bundle: Bundle, folder: Path, image: str) -> None:
    """Gives the site's own Sigint and Dispatch the site's setup, with Relay's image, which has all that ``onboard.py`` needs."""
    site, said = bundle["site"], folder / "site.yaml"
    if not said.exists():
        print(
            f"- No alarm goes off here yet: {said} isn't there. What is in it: https://areed145.github.io/relay/how-to/onboard-a-site/"
        )
        return
    have = read_secrets(site)
    env = {"LATTICE_URL": str(lattice_of(bundle)), "DISPATCH_URL": "http://dispatch:8100", "SIGINT_URL": "http://sigint:8000",
           "ONBOARD_DISPATCH_TOKEN": have["DISPATCH_SETUP_TOKEN"], "ONBOARD_SIGINT_TOKEN": have["SIGINT_API_KEY"]}  # fmt: skip
    if is_hub(bundle):
        env |= {"RELAY_URL": "http://relay:8096", "ONBOARD_RELAY_TOKEN": have["RELAY_TOKEN"],
                "ONBOARD_LATTICE_TOKEN": have["LATTICE_TOKEN"],
                "HELM_URL": "http://helm:8102", "ONBOARD_HELM_TOKEN": have["HELM_SETUP_TOKEN"],
                "SEER_URL": "http://seer:8104", "ONBOARD_SEER_TOKEN": have["SEER_TOKEN"]}  # fmt: skip
    if "documents" in bundle:
        env |= {"DOSSIER_URL": "http://dossier:8106", "ONBOARD_DOSSIER_TOKEN": have["DOSSIER_TOKEN"]}
    got = docker("run", "--rm", "--network", f"ops-os-{site}_default", "--user", f"{os.getuid()}:{os.getgid()}",
                 *(x for k in env for x in ("-e", k)),
                 "-v", f"{links.NATS.parents[1]}:/relay:ro", "-v", f"{folder.resolve()}:/site:ro",
                 "--entrypoint", "python", image, "/relay/tools/onboard.py", "/site",
                 *([] if is_hub(bundle) else ["--only", "dispatch,sigint"]),
                 check=False, given=env)  # fmt: skip
    if got.returncode:
        raise Failed(f"{site} runs, but it didn't take its setup. It has the alarms it had before, if any:\n"
                     f"{(got.stdout + got.stderr).strip()[-1500:]}\nPut it right, and then: {me()} up {folder}")  # fmt: skip
    print("\n".join(f"- {x}" for x in (got.stdout + got.stderr).strip().splitlines()))


def linked(site: str, to: str = "HOME") -> int:
    """How many links it has to its hub, or in another account."""
    got = docker(*of_site(site), "exec", "-T", "nats", "wget", "-qO-", "http://127.0.0.1:8222/leafz", check=False)
    return sum(x.get("account") == to for x in json.loads(got.stdout).get("leafs") or []) if not got.returncode else 0


STANDS_IN = """
import asyncio, json, os, sys
from relay.client import Relay
async def main():
    me, other, people = sys.argv[1:]
    async with Relay("relay", me, servers=["nats://nats:4222"],
                     connect_options={"user": "relay", "password": os.environ["RELAY_NATS_PASSWORD"]}) as r:
        got = await r.request("relay.page.send", {"known": people.split(",")}, site=other, timeout=4)
        print("knows all but:" + ",".join(got.data["unknown"]))
asyncio.run(main())
"""


SENDS = " sends a page for this site when it can't"


def stands_in(bundle: Bundle, neighbor: str) -> str | None:
    """What is wrong with a neighbor that should send this site's pages, as its pager says itself, or None."""
    asks = ("exec", "-T", "relay", "python", "-c", STANDS_IN, bundle["site"], neighbor, ",".join(bundle["people"]))
    got = re.search(r"knows all but:(.*)", docker(*of_site(bundle["site"]), *asks, check=False).stdout)
    if got:
        return f"{neighbor} doesn't know {got[1].replace(',', ', ')}, so it can't page them for this site" if got[1] else None
    if linked(bundle["site"], f"ASK_{links.account(neighbor)}"):
        return f"{neighbor} is linked, but its pager doesn't answer. Its Relay has to run, on a release that has neighbors"
    return f"It isn't linked to its neighbor {neighbor}, so nobody sends its pages when it can't"


def neighborly(bundle: Bundle, have: dict[str, str]) -> None:
    """What each neighbor has to have run, until it lets this site in."""
    for x in near(bundle):
        until = time.monotonic() + 10
        while (wrong := stands_in(bundle, x)) and "isn't linked" in wrong and time.monotonic() < until:
            time.sleep(1)
        print(f"- {wrong or x + SENDS}")
        if wrong and "isn't linked" in wrong:
            print(f"\nRun this at {x}, in Relay's repo. Nothing in it is secret:\n\n"
                  f"  uv run deploy/site/ops_os.py add-neighbor {bundle['site']} --key {link_key.public(have[links.seed(x)])} "
                  f"--people {','.join(bundle['people'])}\n")  # fmt: skip


def for_the_hub(bundle: Bundle, have: dict[str, str]) -> str:
    halves = [link_key.public(have[k]) for k in (link_key.NAME, link_key.READINGS)]
    return (f"uv run deploy/site/ops_os.py add-site {bundle['site']} --key {halves[0]} --readings-key {halves[1]} "
            f"--domains {','.join(domains(bundle))}{' --works-alone' if alone(bundle) else ''}")  # fmt: skip


def joined(bundle: Bundle, have: dict[str, str], wait: float = 12) -> None:
    """Says whether the hub has it, and what to run there: until it is linked, and when the hub has to hear of a change."""
    until = time.monotonic() + wait
    while (n := linked(bundle["site"])) < 2 and time.monotonic() < until:
        time.sleep(1)
    line = for_the_hub(bundle, have)
    kept = place(bundle["site"]) / "at-the-hub"
    known = kept.exists() and kept.read_text() == line
    write(kept, line)
    if n >= 2:
        print(f"It is linked to {bundle['hub']['site']}.")
        if known:
            print(f"If {bundle['hub']['site']} wasn't told yet what this site does now, the line to run there is in {kept}")
            return
    why = "The hub has to know what the site does now" if n >= 2 else f"It isn't linked to {bundle['hub']['site']} yet"
    print(f"\n{why}. Run this there, in Relay's repo. Nothing in it is secret:\n\n  {line}\n")
    if n < 2:
        print("Until then its messages are kept here.")


def agreed(what: str) -> bool:
    return input(f"{what}\nGo on? Type yes: ").strip().lower() == "yes"


def join(at: str, code: str, over_tailscale: bool, tag: str | None, folder: Path | None) -> None:
    """At a new machine: gets it on the network if it has to, installs the site, and asks the hub to let it in."""
    hub = joining.Hub(at if ":" in at else f"{at}:{joining.PORT}", code)
    joining.connect(hub.at, over_tailscale, tag, agreed)
    try:
        got = hub.say()
    except (OSError, ValueError) as e:
        raise Failed(f"The hub at {hub.at} can't be asked: {e}") from None
    if got["status"] == "refused":
        raise Failed("Somebody said no to this site. Get a new line at the hub to try again.")
    site, tell = got["site"], got["tell"]
    folder = folder or Path(site)
    print(f"This machine becomes {site}, a site of {got['hub']}.")

    def let_in(bundle: Bundle, have: dict[str, str]) -> None:
        write(place(site) / "at-the-hub", for_the_hub(bundle, have))
        keys = [link_key.public(have[k]) for k in (link_key.NAME, link_key.READINGS)]
        hub.ask_to_join({"key": keys[0], "readings_key": keys[1], "domains": list(domains(bundle)), "alone": alone(bundle),
                         "reads": [READS[r].what.split(",")[0] for r in bundle["reads"]],
                         "machine": socket.gethostname()})  # fmt: skip
        until = time.monotonic() + 60
        while linked(site) < 2 and time.monotonic() < until:
            time.sleep(1)
        if linked(site) < 2:
            raise Failed(f"{got['hub']} let {site} in, but it isn't linked yet. See what is wrong: {me()} check {folder}")
        print(f"\n{site} is in, and linked to {got['hub']}.")

    if (place(site) / "compose.yaml").exists() and (folder / "bundle.yaml").exists():  # the line was run before
        had = read(folder)
        if had["site"] != site or had.get("hub") != {"site": got["hub"], "address": tell["address"]}:
            raise Failed(f"{folder} is a site already, and not {site} of {got['hub']}. Give this one a folder with --folder.")
        return up(folder, let_in)
    told = {"site": site, "hub": {"site": got["hub"], "address": tell["address"]}} | {
        k: tell[k] for k in ("project", "lattice", "release") if k in tell}  # fmt: skip
    setup(folder, told, let_in)


def let_in_forever(folder: Path) -> None:
    if (folder / HAND).exists():
        token = lambda: token_by_hand(folder, int(time.time() // 300))  # noqa: E731
        return joining.let_in_loop(token, Path(__file__).resolve(), folder)
    site = read(folder)["site"]
    joining.let_in_loop(lambda: read_secrets(site).get("RELAY_TOKEN", ""), Path(__file__).resolve(), folder)


def new_site(folder: Path, name: str, by: str | None) -> None:
    if (folder / HAND).exists():
        return new_site_by_hand(folder.resolve(), name, by)
    bundle = read(folder)
    if "joins" not in bundle:
        raise Failed(f"{bundle['site']} takes no new sites yet. Run {me()} setup {folder}, and say how they reach it.")
    may = bundle["joins"].get("people") or list(bundle["people"])[:1]
    if (by := by or may[0]) not in may:
        raise Failed(f"{by} may not add a site here. {', '.join(may)} may: joins.people in bundle.yaml.")
    tool, at = Path(__file__).resolve(), folder.resolve()
    if "RELAY_TOKEN" not in read_secrets(bundle["site"]):
        raise Failed(f"{bundle['site']} isn't installed for this user. Run this as whoever installed it.")
    joining.new_site(name, by, lambda: read_secrets(bundle["site"])["RELAY_TOKEN"], tool, at, agreed)


def takes_sites(bundle: Bundle, have: dict[str, str]) -> str | None:
    """Why no new site can join now, as Relay says it."""
    try:
        said = joining.call(8096, have["RELAY_TOKEN"], "/api/joins")["problem"]
        return str(said) if said else None
    except (OSError, ValueError, KeyError) as e:
        return f"Relay can't say whether new sites can join: {e}"


READS_BACK = """
import json, os, sys, urllib.error, urllib.parse as q, urllib.request as u
url, org, bucket = sys.argv[1:]
ask = {"query": "from(bucket: %s) |> range(start: -5m) |> limit(n: 1)" % json.dumps(bucket), "type": "flux"}
head = {"Authorization": "Token " + os.environ["SIGINT_INFLUX_TOKEN"], "Content-Type": "application/json"}
try:
    at = url.rstrip("/") + "/api/v2/query?" + q.urlencode({"org": org})
    u.urlopen(u.Request(at, json.dumps(ask).encode(), head), timeout=20).read()
    u.urlopen("http://127.0.0.1:8000/readyz", timeout=20)
except urllib.error.HTTPError as e:
    sys.exit("%s %s" % (e.code, e.read().decode(errors="replace")[:300]))
except OSError as e:
    sys.exit(str(e))
"""


def reads_back(bundle: Bundle) -> str:
    """Why Sigint can't read the site's readings, asked from where it runs and with its token, or nothing."""
    at = historian(bundle)
    args = ("exec", "-T", "sigint", "python", "-c", READS_BACK, at["url"], at["org"], at["bucket"])
    got = docker(*of_site(bundle["site"]), *args, check=False)
    return got.stderr.strip() or "it gave no reason" if got.returncode else ""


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
        n = 2 if is_hub(bundle) else linked(site)
        notes.append("It is running, and lets in " + (", ".join(x["site"] for x in joined_to(site)) or "no other site yet")
                     if is_hub(bundle) else
            f"It is running, and linked to {bundle['hub']['site']}"
            if n >= 2
            else f"It isn't running, or not linked to {bundle['hub']['site']}"
        )
        up_now = docker(*of_site(site), "ps", "--services", "--status", "running").stdout.split()
        down = [x for x in runs(bundle) if x not in up_now]
        if alone(bundle) and "sigint" in up_now and (why := reads_back(bundle)):
            stops.append(f"Sigint can't read the site's readings: {why}")
        if "sign_in" in bundle and "conn" in up_now and (why := finds(bundle)):
            stops.append(f"Nobody can sign in: {why}")
        if "joins" in bundle:
            why = takes_sites(bundle, have)
            stops += [f"No new site can join: {why}"] if why else []
            notes += [] if why else ["New sites can join"]
        if may := [x["site"] for x in lets_in(site)]:
            notes.append(f"It sends a page for {', '.join(may)} when they can't")
        notes += [stands_in(bundle, x) or x + SENDS for x in near(bundle)]
        if not is_hub(bundle):
            notes.append(f"The line that {bundle['hub']['site']} has to have run is in {place(site) / 'at-the-hub'}")
        if down:
            stops.append(f"{', '.join(down)} isn't running here. Start it with: {me()} up {folder}")
    if alone(bundle) and not (folder / "site.yaml").exists():
        notes.append(f"No alarm goes off here: {folder / 'site.yaml'} isn't there")
    for x in [*stops, *notes]:
        print(f"- {x}")
    if stops:
        raise Failed(f"{len(stops)} to put right.")
    print("Nothing stops this site from running.")


def invite(folder: Path, person: str) -> None:
    bundle = read(folder)
    if not passkeys.own(bundle):
        raise Failed("Only a hub with a Pocket ID of its own can do that. Elsewhere, whoever runs the sign-in does.")
    link = passkeys.invite(bundle, read_secrets(bundle["site"]), person)
    print(f"{link}\n\nGive it to {person} and nobody else: whoever opens it first is in as {person}. It works once, within the "
          "hour. They add a passkey on the page that opens.")  # fmt: skip


# At the hub


def mounted(config: dict[str, Any], service: str, inside: str) -> Path:
    for v in config["services"][service].get("volumes", []):
        if v.get("type") == "bind" and v["target"] == inside:
            return Path(v["source"]).resolve()
    raise Failed(f"The hub's {service} doesn't get {inside} from a file on this machine.")


def stop_on_signals() -> None:
    """A connection that drops must not leave it half done."""

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)


def made_here() -> Path | None:
    """The folder of the hub that the wizard installed on this machine, if it did."""
    found = [Path(f.read_text()) for f in place("x").parent.glob("*/folder")]
    if len(found) > 1:
        raise Failed(f"There are several hubs here: {', '.join(map(str, found))}. Say which, with --compose and --env-file.")
    return found[0] if found else None


def add_neighbor(a: argparse.Namespace) -> None:
    """Lets another site ask this one to send a page, and starts this one's pieces again on files that have it."""
    found = [Path(f.read_text()) for f in place("x").parent.glob("*/site-folder")]
    folder = a.folder or (found[0] if len(found) == 1 else None)
    if folder is None:
        raise Failed("Which site is this? Say so with --folder, such as --folder sites/barn. It has to be one that works alone.")
    bundle = read(folder)
    me_, file = bundle["site"], place(bundle["site"]) / "neighbors.json"
    if not alone(bundle) or is_hub(bundle):
        raise Failed(f"{me_} isn't a site that works alone, so it has no pager that could stand in.")
    if a.site in (me_, bundle["hub"]["site"]) or not links.SITE.fullmatch(a.site) or a.site in links.TAKEN:
        raise Failed(f"{a.site} can't be a neighbor of {me_}.")
    if not (file.parent / "compose.yaml").exists():
        raise Failed(f"{me_} doesn't run here yet. Start it first: {me()} up {folder}")
    settled(file.parent, folder)
    was = lets_in(me_)
    there = next((x for x in was if links.account(x["site"]) == links.account(a.site)), None)
    if a.remove:
        if not there:
            raise Failed(f"{me_} doesn't send pages for {a.site}. Nothing was changed.")
        new, what = [x for x in was if x is not there], f"{me_} no longer sends a page for {a.site}"
    else:
        if not links.KEY.fullmatch(a.key or ""):
            raise Failed("--key has to be the public half of a key: that starts with U and has 56 letters and digits.")
        if there and there != {"site": a.site, "key": a.key} and not a.replace:
            raise Failed(f"{me_} knows {there['site']} by another key. If {a.site} has a new one, say --replace: whoever has the "
                         "old one is then shut out.")  # fmt: skip
        new = [*(x for x in was if x is not there), {"site": a.site, "key": a.key}]
        what = f"{me_} sends a page for {a.site} when that can't"
        if unknown := [p for p in (a.people or "").split(",") if p and p not in bundle["people"]]:
            print(f"{me_} doesn't know {', '.join(unknown)}, whom {a.site} pages. Add them to people in "
                  f"{folder / 'bundle.yaml'}, and then: {me()} up {folder}")  # fmt: skip
    print(f"{what}, and nothing else. NATS and Relay here start again, for some seconds."
          + ("" if was or a.remove else " Port 7422 opens to the network."))  # fmt: skip
    if not a.yes and input("Go on? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    write_down(file, was, new, bundle, folder, f"{me_} didn't take it")
    print(f"{what}.")


def write_down(file: Path, was: list[Any], new: list[Any], bundle: Bundle, folder: Path, no: str) -> None:
    """Keeps a list that the site's files are made from, and starts the site on it, or on the one before if it doesn't start."""
    stop_on_signals()
    try:
        write(file, json.dumps(new, indent=1))
        start(bundle, folder)
    except (Failed, OSError, KeyboardInterrupt) as e:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):  # going back is not cut short
            signal.signal(sig, signal.SIG_IGN)
        write(file, json.dumps(was, indent=1))
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # the terminal may be gone, and then a print fails
                start(bundle, folder)
        except (Failed, OSError) as also:
            raise Failed(f"{no}: {str(e) or 'stopped'}\nIt DOESN'T RUN without it either: {also}") from None
        raise Failed(f"{no}, and runs without it again: {str(e) or 'stopped'}") from None


def let_in(a: argparse.Namespace, folder: Path) -> None:
    with changing(read(folder)["site"]):
        let_in_alone(a, folder)


def let_in_alone(a: argparse.Namespace, folder: Path) -> None:
    """Writes the site down, and starts the hub's pieces again on files that have it."""
    bundle = read(folder)
    hub, file = bundle["site"], place(bundle["site"]) / "sites.json"
    settled(file.parent, folder)
    was = joined_to(hub)
    wanted = set(a.domains.split(","))
    if more := sorted(wanted - set(domains(bundle))):
        raise Failed(f"This hub doesn't carry {', '.join(more)}, which {a.site} sends.")
    if a.site == hub:
        raise Failed(f"{a.site} is the hub itself.")
    one = {"site": a.site, "key": a.key, "readings_key": a.readings_key, "alone": a.works_alone}
    there = next((x for x in was if x["site"] == a.site), None)
    if there == one:  # a try that was cut short may have written it down and no more
        start(bundle, folder)
        print(f"The hub has {a.site} already, and runs on that.")
        return
    if there and (there["key"], there["readings_key"]) != (a.key, a.readings_key) and not a.replace:
        raise Failed(f"The hub knows {a.site} by other keys. If it has new ones, say --replace: whoever has the old ones is "
                     "then shut out.")  # fmt: skip
    if account_taken := [x["site"] for x in was if x["site"] != a.site and links.account(x["site"]) == links.account(a.site)]:
        raise Failed(f"{a.site} differs from {account_taken[0]} only by - and _. Give it another name.")
    print(f"Lets {a.site} link in to {hub}, and speak for itself only. "
          "NATS, Relay and Dispatch here start again, for some seconds.")  # fmt: skip
    if not a.yes and input("Go on? Type yes: ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    write_down(file, was, [*(x for x in was if x["site"] != a.site), one], bundle, folder, "The hub didn't take it")
    print(f"{a.site} can link in now.")
    if a.works_alone:
        print(f"If this hub worked {a.site}'s alarms until now, take its setup away from Sigint and Dispatch here: "
              "https://areed145.github.io/relay/how-to/a-site-that-works-alone/#4-turn-it-over")  # fmt: skip


def add_site(a: argparse.Namespace) -> None:
    """Edits the two files that the hub runs on, has NATS check its own, and puts both back if the hub doesn't take them."""
    for k in (a.key, a.readings_key):
        if not links.KEY.fullmatch(k):
            raise Failed(f"{k} isn't the public half of a key: that starts with U and has 56 letters and digits.")
    if not links.SITE.fullmatch(a.site) or a.site in links.TAKEN:
        raise Failed(f"{a.site} can't be a site's name.")
    if not a.compose and (folder := a.folder or made_here()):
        return add_by_hand(a, folder.resolve()) if (folder / HAND).exists() else let_in(a, folder)
    a.compose = a.compose or [links.NATS.parent / "docker-compose.hub.yml"]
    base = ["compose", *(x for f in a.compose for x in ("-f", str(f))), "--env-file", str(a.env_file)]
    nats, relay, conf, _ = hub_files(base)
    for x in files_of(runs_on(base, "nats")):
        if os.path.isfile(x.parent / HAND):  # which is no, and not an error, where this user may not look
            raise Failed(f"This hub runs on the files in {x.parent}. Say so: --folder {x.parent}. Nothing was changed.")
    new_enough(base)
    was = {nats: nats.read_text(), relay: relay.read_text()}
    its = links.add_to_relay(was[relay], a.site, a.domains.split(","), a.works_alone)
    swap(a, base, conf, was, {nats: with_site(was[nats], a), relay: its})


def hub_files(base: list[str]) -> tuple[Path, Path, str, dict[str, Any]]:
    """NATS's file and Relay's on this machine, what NATS calls its own, and the whole of what compose makes of it."""
    config = json.loads(docker(*base, "config", "--format", "json").stdout)
    command = config["services"]["nats"].get("command") or []
    conf = command[command.index("-c") + 1] if "-c" in command else "/etc/nats/hub.conf"
    own = config["services"]["relay"]["environment"]["RELAY_CONFIG"]
    return mounted(config, "nats", conf), mounted(config, "relay", own), conf, config


def new_enough(base: list[str]) -> None:
    version = re.search(r"v(\d+)\.(\d+)\.(\d+)", docker(*base, "run", "--rm", "--no-deps", "-T", "nats", "--version").stdout)
    if not version or not holds(tuple(int(x) for x in version.groups())):
        raise Failed(
            "The hub needs NATS 2.14.10 or later (2.15.3 of the 2.15 ones): "
            "an older one doesn't hold a site's link to its limits."
        )


def with_site(text: str, a: argparse.Namespace) -> str:
    """NATS's file of a hub, with this site in it."""
    there = links.keys(text, a.site)
    if there is None:
        return links.add_to_nats(text, a.site, a.key, a.readings_key)
    if there == (a.key, a.readings_key):
        return text
    if not a.replace:
        raise Failed(f"The hub knows {a.site} by other keys. If it has new ones, say --replace: whoever has the old ones is "
                     "then shut out.")  # fmt: skip
    return links.new_keys(text, a.site, a.key, a.readings_key)


def swap(a: argparse.Namespace, base: list[str], conf: str, was: dict[Path, str], new: dict[Path, str],
         keep: Callable[[bool], None] = lambda _: None) -> None:  # fmt: skip
    """Has the hub run on the new files, or on the ones it had. ``keep`` hears which, before they change."""
    nats, relay = new
    runs = {nats: "nats", relay: "relay"}
    late = [
        f for f in new if not loaded(base, runs[f], f)
    ]  # changed since it was read, by a person or by a try that was cut short
    if new == was and not late:
        keep(True)
        print(f"The hub has {a.site} already. Nothing was changed.")
        rest(a)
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
    stop_on_signals()
    begun: list[str] = []
    try:
        keep(True)
        for f in new:
            if new[f] != f.read_text():
                put(f, new[f])
        tried(base, conf)
        take(base, runs, begun)
    except (Failed, OSError, KeyboardInterrupt) as e:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):  # going back is not cut short
            signal.signal(sig, signal.SIG_IGN)
        how = go_back(base, was, runs, begun)  # first, since a full disk may keep the list from being written
        try:
            keep(False)
        except OSError as also:
            how += f"\nThe list of sites could NOT be put back ({also}): take {a.site} out of it by hand."
        raise Failed(f"The hub didn't take it: {str(e) or 'stopped'}\n{how}") from None
    print(f"{a.site} can link in now.")
    for f in new:
        if (
            subprocess.run(["git", "-C", str(f.parent), "ls-files", "--error-unmatch", f.name], capture_output=True).returncode
            == 0
        ):
            print(f"{f} is in Git: commit it, or the next update may undo this.")
    rest(a)


# A hub that was set up by hand (#887). Its files are in a checkout, which an update replaces, so its sites are listed in a folder
# beside it, and NATS and Relay run on files there: the checkout's, with the sites and the door for new ones added.
HAND = "hub.yaml"


def by_hand(folder: Path) -> dict[str, Any]:
    """hub.yaml: ``compose``, the command that this hub's compose is run with, and ``joins``, as in a bundle."""
    file = folder / HAND
    try:
        said = yaml.safe_load(file.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise Failed(f"{file} can't be read: {e}") from None
    if not isinstance(said, dict) or set(said) - {"compose", "joins"}:
        raise Failed(f"{file} has compose and maybe joins, and nothing else.")
    line = said.get("compose")
    if not isinstance(line, list) or not all(isinstance(x, str) and x for x in line) or not line or not line[0].startswith("/"):
        raise Failed(f"{file}: compose has to be a list that starts with a whole path, such as [/usr/bin/docker, compose, -f, "
                     "/root/relay/deploy/docker-compose.hub.yml, --env-file, /root/relay/deploy/hub.env].")  # fmt: skip
    if "joins" in said:
        people = said["joins"].get("people") if isinstance(said["joins"], dict) else None
        if not isinstance(people, list) or not people:
            raise Failed(f"{file}: joins.people has to say who may add a site.")
        if wrong := joining.faults({"size": "hub", "people": {str(p): {} for p in people}, "joins": said["joins"]}):
            raise Failed("\n".join(f"{file}: {x}" for x in wrong))
    return said


def listed(folder: Path) -> list[dict[str, Any]]:
    file = folder / "sites.json"
    return list(json.loads(file.read_text())) if file.exists() else []


def over(folder: Path) -> list[str]:
    """The hub's own compose, with the files in this folder over the checkout's."""
    return [*by_hand(folder)["compose"], "-f", str(folder / "compose.json")]


MAKING = "OPS_OS_MAKES_HUB_FILES"  # for what this starts: the hub's own compose may not lead back here
UV = os.environ.get("UV") or shutil.which("uv") or "uv"  # uv says where it is. An updater's PATH may not have it


def make(folder: Path, sites: list[dict[str, Any]]) -> tuple[dict[Path, str], str, dict[str, Any]]:
    """What NATS and Relay should run on, as the checkout is now: nothing is written. Without a site and without ``joins`` they
    are the checkout's own, to the letter. Also what NATS calls its file, and what compose makes of the hub."""
    own = by_hand(folder)
    os.environ[MAKING] = "1"
    nats, relay, conf, config = hub_files(own["compose"])
    said, text = nats.read_text(), relay.read_text()
    for x in sites:
        a = argparse.Namespace(site=x["site"], key=x["key"], readings_key=x["readings_key"], replace=True)
        said, text = with_site(said, a), links.add_to_relay(text, x["site"], x["domains"], x["alone"])
    if "joins" in own:
        its = yaml.safe_load(text)
        if "joins" in its:
            raise Failed(f"{relay} has joins already. Take it out there: {folder / HAND} has it.")
        bundle = {"project": its.get("namespace") or its.get("deployment") or its["site"], "joins": own["joins"]}
        text = text.rstrip("\n") + "\n" + yaml.safe_dump({"joins": joining.config(bundle, RELEASES)}, sort_keys=False)
    return {folder / "nats.conf": said, folder / "relay.yaml": text}, conf, config


def lay(folder: Path, files: dict[Path, str], conf: str, config: dict[str, Any]) -> None:
    """Writes them, each only if it changed, so that what runs on one that didn't goes on."""
    (nats, relay), inside = files, config["services"]["relay"]["environment"]["RELAY_CONFIG"]
    add = {"nats": {"volumes": [f"{nats}:{conf}:ro"]}, "relay": {"volumes": [f"{relay}:{inside}:ro"]}}
    if "joins" in by_hand(folder):
        add["relay"]["ports"] = [f"{joining.PORT}:{joining.PORT}"]
    for file, text in (files | {folder / "compose.json": json.dumps({"services": add}, indent=1)}).items():
        if not file.exists() or file.read_text() != text:
            write(file, text)


def script(folder: Path) -> None:
    """What to run this hub's compose with from then on."""
    line = shlex.join([UV, "run", str(Path(__file__).resolve()), "hub-files", str(folder)])
    write(folder / "compose", f"""#!/bin/sh
# Made by ops_os.py. Runs this hub's compose on the files in this folder, made again from the checkout first.
set -e
{line}
exec {shlex.join(over(folder))} "$@"
""", 0o755)  # fmt: skip


# What the hub last started on, whole. The files themselves may be newer: an update of the checkout can't be tried before it runs.
RAN = "ran"
RUNS = {"nats": "nats.conf", "relay": "relay.yaml"}


def well(folder: Path) -> None:
    (folder / RAN).mkdir(exist_ok=True)
    for name in ("nats.conf", "relay.yaml", "compose.json"):
        write(folder / RAN / name, (folder / name).read_text())


def ran(folder: Path) -> dict[Path, str]:
    """An update starts the hub without this command, so what is well now counts before what was at the last ``up``."""
    runs = {s for s, f in RUNS.items() if (folder / "compose.json").exists() and loaded(over(folder), s, folder / f)}
    for name, services in (("nats.conf", ["nats"]), ("relay.yaml", ["relay"]), ("compose.json", ["nats", "relay"])):
        file = folder / name
        if file.exists() and runs.issuperset(services):
            (folder / RAN).mkdir(exist_ok=True)
            write(folder / RAN / name, file.read_text())
    return {folder / f.name: f.read_text() for f in (folder / RAN).glob("[!.]*")}


def runs_on(base: list[str], service: str) -> dict[str, Any] | None:
    """The container that is there for it, which may have stopped."""
    which = docker(*base, "ps", "-aq", service).stdout.split()
    return dict(json.loads(docker("inspect", which[0]).stdout)[0]) if which else None


def files_of(container: dict[str, Any] | None) -> set[Path]:
    return {Path(m["Source"]).resolve() for m in (container or {}).get("Mounts", []) if m.get("Type") == "bind"}


def hub_up(folder: Path) -> None:
    """Has the hub run on the folder's files, or on what it ran on before if it doesn't take them. Then the service."""
    with changing(str(folder)):  # a whole path, so its lock is in that folder
        own, nats, relay = by_hand(folder), folder / "nats.conf", folder / "relay.yaml"
        sites = listed(folder)
        files, conf, config = make(folder, sites)
        if sites:
            new_enough(own["compose"])
        now = {s: runs_on(own["compose"], s) for s in ("nats", "relay")}
        if not now["nats"] or not now["relay"]:
            raise Failed("This hub's NATS and Relay aren't there. Start them as you do, and then this. Nothing was changed.")
        here = [s for s, f in RUNS.items() if folder / f in files_of(now[s])]  # and not on the checkout's
        names = ("nats.conf", "relay.yaml", "compose.json", "compose")
        had = {folder / x: (folder / x).read_text() for x in names if (folder / x).exists()} | (ran(folder) if here else {})
        begun: list[str] = []
        stop_on_signals()
        try:
            lay(folder, files, conf, config)
            tried(over(folder), conf)
            opened = f"{joining.PORT}/tcp" in (now["relay"]["HostConfig"].get("PortBindings") or {})
            if opened != ("joins" in own):
                os.utime(relay)  # the file may be the same, and the port isn't
            take(over(folder), {nats: "nats", relay: "relay"}, begun)
            script(folder)
            well(folder)
        except (Failed, OSError, KeyboardInterrupt) as e:
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):  # going back is not cut short
                signal.signal(sig, signal.SIG_IGN)
            how = as_it_was(folder, here, had, own["compose"], begun)
            raise Failed(f"The hub didn't take it: {str(e) or 'stopped'}\n{how}") from None
        site = yaml.safe_load(files[relay])["site"]
        todo = joining.keep_running(site, Path(__file__).resolve(), folder, place("x").parent.resolve(), "joins" in own)
    print(f"{site} runs on the files in {folder}. Run its compose with {folder / 'compose'} from now on: without that, it goes "
          "back to the checkout's files, and the sites that were added here are shut out.")  # fmt: skip
    print(todo or ("New sites can join." if "joins" in own else "It takes no new sites with a code."))
    line = str(joining.config({"project": site, "joins": own["joins"]}, RELEASES)["command"]) if "joins" in own else ""
    if line and not there_is(line):
        print(f"The line for a new machine can't work yet: the newest release of Ops OS has no join.sh. It starts with: {line}")


def there_is(line: str) -> bool:
    try:
        with urllib.request.urlopen(line.split()[2], timeout=10):
            return True
    except urllib.error.HTTPError:
        return False
    except OSError:  # no way to the internet from here says nothing about the new machine
        return True


def as_it_was(folder: Path, here: list[str], had: dict[Path, str], own: list[str], begun: list[str]) -> str:
    """Has NATS and Relay run on what they ran on before, if they were stopped for this, and says how that went. ``here`` are
    those that ran on this folder's files, and ``had`` is what was in it."""
    wrong = []
    try:
        for name in ("nats.conf", "relay.yaml", "compose.json", "compose"):
            file = folder / name
            if file not in had:
                file.unlink(missing_ok=True)
            elif not file.exists() or file.read_text() != had[file]:
                write(file, had[file], 0o755 if name == "compose" else 0o644)
    except OSError as e:
        wrong.append(f"The files in {folder} could NOT be put back: {e}")
    for service in begun:
        base = over(folder) if service in here else own
        try:
            docker(*base, "up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--no-deps", "--force-recreate", service)
        except (Failed, OSError) as e:
            wrong.append(f"{service} DOESN'T RUN on what it had either: {e}\nStart it with: {shlex.join(base)} up -d --no-build")
    return "\n".join(wrong) or "It runs on what it had."


def remake(folder: Path) -> None:
    """For ``compose`` in the folder: the checkout may have been updated since. What runs goes on with what it has read."""
    if MAKING in os.environ:
        raise Failed(f"compose in {folder / HAND} leads back to {folder / 'compose'}, which would go round for good. Have it "
                     "name the hub's own compose.")  # fmt: skip
    with changing(str(folder)):
        lay(folder, *make(folder, listed(folder)))


def hub_check(folder: Path) -> None:
    own, sites = by_hand(folder), listed(folder)
    files, _, config = make(folder, sites)
    late = [s for s, f in (("nats", folder / "nats.conf"), ("relay", folder / "relay.yaml"))
            if not f.exists() or f.read_text() != files[f] or not loaded(over(folder), s, f)]  # fmt: skip
    print(f"- It lets in {', '.join(x['site'] for x in sites) or 'no site'}, beside those of the checkout")
    wrong = [f"{x} doesn't run on what the checkout and this folder say now. Run: {me()} up {folder}" for x in late]
    if "joins" in own and (why := takes_sites({}, config["services"]["relay"]["environment"])):
        wrong.append(f"No new site can join: {why}")
    for x in wrong:
        print(f"- {x}")
    if wrong:
        raise Failed(f"{len(wrong)} to put right.")
    print("- New sites can join" if "joins" in own else "- It takes no new sites with a code")


def add_by_hand(a: argparse.Namespace, folder: Path) -> None:
    """Writes the site down in the folder, and has the hub run on files that have it."""
    with changing(str(folder)):
        own = by_hand(folder)["compose"]
        on = all(folder / f in files_of(runs_on(own, s)) for s, f in RUNS.items())
        before = ran(folder) if on else {}
        if not before:
            raise Failed(f"The hub doesn't run on the files in {folder} yet. First: {me()} up {folder}")
        was, domains_ = listed(folder), a.domains.split(",")
        others = [x for x in was if x["site"] != a.site]
        there = next((x for x in was if x["site"] == a.site), None)
        if there and (there["key"], there["readings_key"]) != (a.key, a.readings_key) and not a.replace:
            raise Failed(f"The hub knows {a.site} by other keys. If it has new ones, say --replace: whoever has the old ones is "
                         "then shut out.")  # fmt: skip
        without, conf, config = make(folder, others)
        with_site(without[folder / "nats.conf"], a)  # the checkout may know it by other keys
        one = {"site": a.site, "key": a.key, "readings_key": a.readings_key, "domains": domains_, "alone": a.works_alone}
        new = make(folder, [*others, one])[0]
        new_enough(by_hand(folder)["compose"])

        def keep(takes: bool) -> None:
            write(folder / "sites.json", json.dumps([*others, one] if takes else was, indent=1))

        lay(folder, {f: f.read_text() for f in new}, conf, config)  # compose.json, if what it says is older
        swap(a, over(folder), conf, {f: before[f] for f in new}, new, keep)
        try:
            well(folder)
        except OSError as e:  # the site is in, and the next look sees to it
            print(f"Couldn't keep a copy of what the hub runs on: {e}")


@functools.lru_cache(maxsize=1)
def token_by_hand(folder: Path, _now: int) -> str:
    """Relay's token, which compose has from the hub's env file. Asked again every few minutes, in case it is another."""
    return str(hub_files(by_hand(folder)["compose"])[3]["services"]["relay"]["environment"].get("RELAY_TOKEN") or "")


def new_site_by_hand(folder: Path, name: str, by: str | None) -> None:
    may = by_hand(folder).get("joins", {}).get("people")
    if not may:
        raise Failed(f"This hub takes no new sites yet. Put joins in {folder / HAND}, and then: {me()} up {folder}")
    if (by := by or may[0]) not in may:
        raise Failed(f"{by} may not add a site here. {', '.join(may)} may: joins.people in {HAND}.")
    joining.new_site(name, by, lambda: token_by_hand(folder, int(time.time() // 300)), Path(__file__).resolve(), folder, agreed)
    if any(x["site"] == name and x["alone"] for x in listed(folder)):
        rest(argparse.Namespace(site=name, works_alone=True))


def rest(a: argparse.Namespace) -> None:
    """What a site that works alone still needs of the hub's Dispatch and Sigint, which this command doesn't know the files of."""
    if a.works_alone:
        print(f"\nStill to do here, or both work {a.site}'s alarms and its people are paged twice:\n"
              f"  1. In the config of this hub's Dispatch, add {a.site} under sites, and restart it:\n\n"
              f"       sites:\n         {a.site}: {{}}\n\n"
              f"  2. If this hub worked {a.site}'s alarms until now, take its setup away from Sigint and Dispatch here:\n"
              "     https://areed145.github.io/relay/how-to/a-site-that-works-alone/#4-turn-it-over")  # fmt: skip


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
    """Whether the service runs on this file, and has started since it last changed. ``git pull`` and editors put a new file in
    the old one's place, and an env file can name another one: a running container sees neither."""
    which = docker(*base, "ps", "-q", service).stdout.split()
    if not which:
        return False
    has = json.loads(docker("inspect", which[0]).stdout)[0]
    at, part, rest = re.fullmatch(r"([^.Z+]+)(\.\d+)?(.*)", has["State"]["StartedAt"]).groups()  # type: ignore[union-attr]
    started = dt.datetime.fromisoformat(at + rest.replace("Z", "+00:00")).timestamp() + float(part or 0)  # to the nanosecond
    mounts = any(Path(m["Source"]).resolve() == file for m in has["Mounts"])
    runs = bool(has["State"]["Running"]) and not has["State"].get("Restarting")
    return mounts and runs and started > file.stat().st_ctime


def take(base: list[str], runs: dict[Path, str], begun: list[str]) -> None:
    """Has NATS, and then Relay, start on the files as they are, in new containers. NATS could read its file again as it runs, but
    it says nothing when it refuses, and it keeps a link that is up when its key is replaced. ``begun`` gets each one stopped."""
    for file, service in runs.items():
        if loaded(base, service, file):
            continue
        time.sleep(max(0.0, file.stat().st_ctime + 1.1 - time.time()))  # so that it is clear which came first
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
    u = sub.add_parser("upgrade", help="go to a newer release, with a copy of the stores to go back to")
    u.add_argument("folder", type=Path)
    u.add_argument("--to", default="latest", help="the release, such as 2027.01.05 (default: the newest)")
    b = sub.add_parser("rollback", help="undo the last upgrade")
    b.add_argument("folder", type=Path)
    b.add_argument("--by", help="at a hub: the person in whose name Helm holds every command afterwards")
    for x in (u, b):
        x.add_argument("--yes", action="store_true", help="don't ask")
    i = sub.add_parser("invite", help="at a hub with a Pocket ID of its own: a link for somebody's first passkey, or a lost one")
    i.add_argument("folder", type=Path)
    i.add_argument("person")
    s = sub.add_parser("add-site", help="at the hub: let a site link in")
    s.add_argument("site")
    s.add_argument("--key", required=True, help="the public half of the key of its link")
    s.add_argument("--readings-key", required=True, help="the same of its second link, for readings")
    s.add_argument("--domains", required=True, help="what it will send, such as ha,z2m")
    s.add_argument("--works-alone", action="store_true", help="it has a Sigint and a Dispatch of its own, and pages its people")
    s.add_argument(
        "--compose", type=Path, action="append", help="the hub's compose file (default: deploy/docker-compose.hub.yml)"
    )
    s.add_argument(
        "--env-file", type=Path, default=links.NATS.parent / "hub.env", help="the hub's env file (default: deploy/hub.env)"
    )
    s.add_argument("--folder", type=Path, help="this hub's folder, if the machine has several that the wizard installed")
    s.add_argument("--replace", action="store_true", help="the site has new keys")
    s.add_argument("--yes", action="store_true", help="don't ask")
    n = sub.add_parser("add-neighbor", help="at a site that works alone: send a page for another site when that can't")
    n.add_argument("site", help="the other site")
    n.add_argument("--key", help="the public half of the key of its link")
    n.add_argument("--people", help="whom it pages, to say which of them aren't known here")
    n.add_argument("--folder", type=Path, help="this site's folder, if the machine has several")
    n.add_argument("--replace", action="store_true", help="the other site has a new key")
    n.add_argument("--remove", action="store_true", help="stop doing that, and shut its key out")
    n.add_argument("--yes", action="store_true", help="don't ask")
    x = sub.add_parser("new-site", help="at a hub: the line to run at a new site, and your yes once it asks to join")
    x.add_argument("folder", type=Path, help="the hub's folder")
    x.add_argument("name", help="what the new site is called, such as barn")
    x.add_argument("--by", help="who says yes (default: the first who may)")
    j = sub.add_parser("join", help="at a new site: install it, and have the hub let it in. The hub gives the line")
    j.add_argument("hub", help="the hub's address")
    j.add_argument("code", help="from the hub. It works once")
    j.add_argument("--tailscale", action="store_true", help="offer Tailscale if this machine doesn't reach the hub yet")
    j.add_argument("--tag", help="what this machine is on that tailnet, such as tag:ops-site, in place of a person's own")
    j.add_argument("--folder", type=Path, help="the site's folder (default: its name, here)")
    f = sub.add_parser("hub-files", help="at a hub set up by hand: make NATS's and Relay's files again from the checkout")
    f.add_argument("folder", type=Path, help="the folder that has its hub.yaml")
    w = sub.add_parser("let-in", help="at a hub: let in the sites that a person approves, for as long as this runs")
    w.add_argument("folder", type=Path)
    a = p.parse_args()
    try:
        if a.step == "join":
            join(a.hub, a.code, a.tailscale, a.tag, a.folder)
        elif a.step == "new-site":
            new_site(a.folder, a.name, a.by)
        elif a.step == "let-in":
            let_in_forever(a.folder)
        elif a.step == "add-neighbor":
            add_neighbor(a)
        elif a.step == "invite":
            invite(a.folder, a.person)
        elif a.step == "add-site":
            add_site(a)
        elif a.step == "upgrade":
            with changing(read(a.folder)["site"]):
                upgrade(a.folder, a.to, a.yes)
        elif a.step == "rollback":
            with changing(read(a.folder)["site"]):
                rollback(a.folder, a.yes, a.by)
        elif a.step == "hub-files":
            remake(a.folder.resolve())
        elif a.step in ("up", "check") and (a.folder / HAND).exists():
            {"up": hub_up, "check": hub_check}[a.step](a.folder.resolve())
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
