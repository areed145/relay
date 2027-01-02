"""NATS's files for any site, made from the ones this repo ships for ``hewie`` and its hub ``lake``.

There is one copy of each limit and import: ``deploy/nats/hub.twolinks.conf`` and ``leaf.twolinks.conf``.
Another site's are those, with its own name and keys.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

NATS = Path(__file__).resolve().parents[1] / "nats"
sys.path.insert(0, str(NATS))
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")  # as Relay's subjects have it
SITE = re.compile(r"[a-z][a-z0-9_-]{0,63}")  # NATS can take one that starts with a digit for a number
PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")  # an organization or a bucket in InfluxDB
# what NATS's files use for something else, and what they or YAML take for a yes, a no or nothing
TAKEN = {"home", "sys", "relay", "devices", "on", "off", "yes", "no", "true", "false", "null"}
KEY = re.compile(r"U[A-Z2-7]{55}")


class Failed(Exception):
    """Said to the person as it is."""


def account(site: str) -> str:
    return site.upper().replace("-", "_")


def renamed(text: str, site: str) -> str:
    """The shipped lines about ``hewie``, about another site. Comments are left behind, since they are about that house."""
    bare = "\n".join(x.rstrip() for x in re.sub(r"(?m)(^|\s)#.*$", "", text).splitlines() if x.strip())
    return bare.replace("HEWIE", account(site)).replace("hewie", site)


def block(conf: str, name: str) -> str:
    """One account, as it stands in the file."""
    found = re.search(rf"(?ms)^  {re.escape(name)} \{{.*?^  \}}\n", conf)
    if not found:
        raise Failed(
            f"The hub's NATS file has no account {name}. "
            "It has to be one like deploy/nats/hub.twolinks.conf: see Security in the docs."
        )
    return found[0]


def leaf(site: str, address: str, store: str, devices: list[str]) -> str:
    """The NATS file of a site. ``devices`` are the topics that MQTT devices there may use."""
    conf = renamed((NATS / "leaf.twolinks.conf").read_text(), site)
    conf = conf.replace("$HUB_LEAF_URL", f'"nats-leaf://{address}"').replace(
        f"${account(site)}_NATS_PASSWORD", "$SITE_NATS_PASSWORD"
    )
    conf, n = re.subn(r"max_file_store: \S+", f"max_file_store: {store}", conf)
    return with_devices(conf, devices)


def with_neighbors(conf: str, site: str, asks: dict[str, str], lets_in: list[dict[str, str]]) -> str:
    """The NATS file of a site, with a link to each neighbor that it asks to send a page, and one from each that may ask it (#88).
    Each link has an account of its own, which passes that one request and its answer, and nothing else of either site."""
    remotes, accounts, imports, exports = "", "", "", ""
    for name, address in asks.items():
        own, subject = f"ASK_{account(name)}", f"rpc.relay.{name}.page.send"
        remotes += f'    {{ url: "nats-leaf://{address}", nkey: ${seed(name)}, account: {own} }}\n'
        accounts += f'  {own} {{ exports: [ {{ service: "{subject}", accounts: [HOME] }} ] }}\n'
        imports += f'      {{ service: {{ account: {own}, subject: "{subject}" }} }}\n'
    asked = f"rpc.relay.{site}.page.send"
    for x in lets_in:
        own = f"FROM_{account(x['site'])}"
        accounts += f"""  {own} {{
    users: [ {{ nkey: {x["key"]}, permissions: {{
      publish: {{ allow: ["{asked}"] }}, subscribe: {{ allow: ["_INBOX.>", "_R_.>"] }} }} }} ]
    imports: [ {{ service: {{ account: HOME, subject: "{asked}" }} }} ]
  }}
"""
    if lets_in:
        exports = f'      {{ service: "{asked}", accounts: [{", ".join("FROM_" + account(x["site"]) for x in lets_in)}] }}\n'
        conf = conf.replace("leafnodes {\n", "leafnodes {\n  listen: 0.0.0.0:7422\n", 1)
    conf = conf.replace("  remotes: [\n", "  remotes: [\n" + remotes, 1)
    both = (f"    imports: [\n{imports}    ]\n" if imports else "") + (f"    exports: [\n{exports}    ]\n" if exports else "")
    conf = conf.replace("    jetstream: enabled\n", "    jetstream: enabled\n" + both, 1)
    return conf.replace("  SYS {", accounts + "  SYS {", 1)


def seed(neighbor: str) -> str:
    """The name of the secret that a site links in to a neighbor with."""
    return f"NEIGHBOR_{account(neighbor)}_SEED"


def hub(site: str, store: str, devices: list[str], joined: list[dict[str, str]]) -> str:
    """The NATS file of a hub: the shipped one with its own name, and the sites that may link in."""
    shipped = (NATS / "hub.twolinks.conf").read_text()
    bare = renamed(shipped, "hewie")
    for name in ("HEWIE", "HEWIE_READINGS"):
        bare = bare.replace(block(bare, name), "")
    bare = re.sub(r"(?m)^ +\{ (stream|service): \{ account: HEWIE.*\n", "", bare)
    bare = bare.replace("accounts: [HEWIE]", "accounts: [NOBODY]")
    conf = bare.replace("$LAKE_NATS_PASSWORD", "$SITE_NATS_PASSWORD")
    conf = re.sub(r"\blake\b", site, conf)
    conf = re.sub(r"max_file_store: \S+", f"max_file_store: {store}", conf)
    conf = conf.replace("  SYS {", "  NOBODY {}\n  SYS {")  # an export that names no account is for all of them
    for x in joined:
        conf = add_to_nats(conf, x["site"], x["key"], x["readings_key"])
    return with_devices(conf, devices)


def with_devices(conf: str, devices: list[str]) -> str:
    if not devices:
        return re.sub(r"(?ms)^mqtt \{.*?^\}\n", "", conf)
    topics = ", ".join(f'"{t}.>"' for t in devices)
    user = f"""      {{ user: devices, password: $DEVICES_PASSWORD, allowed_connection_types: ["MQTT"],
        permissions: {{
          publish: {{ allow: [{topics}] }}
          subscribe: {{ allow: [{topics}, "$MQTT.sub.>", "$MQTT.deliver.pubrel.>"] }}
        }} }}
"""
    return conf.replace("    users: [\n", "    users: [\n" + user, 1)


def add_to_nats(conf: str, site: str, key: str, readings: str) -> str:
    """The hub's NATS file with one more site. Everything that is there stays as it is."""
    shipped = (NATS / "hub.twolinks.conf").read_text()
    name, own = account(site), (account(site), f"{account(site)}_READINGS")
    if any(re.search(rf"(?m)^  {x} \{{", conf) for x in own):
        raise Failed(f"The hub's NATS file has an account {name} already.")
    home = block(conf, "HOME")
    hub = re.search(r'"relay\.([a-z0-9_-]+)\.site\.heartbeat"', home)
    if hub and hub[1] == site:
        raise Failed(f"{site} is the hub itself.")
    imports = re.search(r"(?m)^    imports: \[\n", home)
    if not hub or not imports:
        raise Failed(
            "The hub's NATS file gives no site an account of its own yet. "
            "Move it to hub.twolinks.conf first: see Security in the docs."
        )
    lines = [x for x in block(shipped, "HOME").splitlines() if re.search(r"account: HEWIE(_READINGS)?,", x)]
    new = home.replace(imports[0], imports[0] + renamed("\n".join(lines), site) + "\n")
    for subject in (f"relay.{hub[1]}.site.heartbeat", f"rpc.relay.{hub[1]}.reach.read"):
        new, n = re.subn(rf'("{re.escape(subject)}", accounts: \[)([^\]]*)\]', rf"\g<1>\g<2>, {name}]", new)
        if n != 1:
            raise Failed(f"The hub's NATS file doesn't share {subject} with its sites in the way this command knows.")
    links = renamed(block(shipped, "HEWIE") + block(shipped, "HEWIE_READINGS"), site).replace("relay.lake.", f"relay.{hub[1]}.")
    links = links.replace(f"${name}_LINK_KEY", key).replace(f"${name}_READINGS_KEY", readings)
    return conf.replace(home, new + links + "\n")


def keys(conf: str, site: str) -> tuple[str, str] | None:
    """The keys that the hub's file has for a site: each may be the name of a variable."""
    name = account(site)
    if not re.search(rf"(?m)^  {name} \{{", conf):
        return None
    if f'"*.{site}.*.*"' not in block(conf, name):
        raise Failed(f"The hub has another site whose name differs from {site} only by - and _. Give this one another name.")
    got = [re.search(r"nkey: (\S+?),", block(conf, x)) for x in (name, f"{name}_READINGS")]
    if not all(got):
        raise Failed(f"The account {name} in the hub's NATS file has no key.")
    return got[0][1], got[1][1]  # type: ignore[index]


def new_keys(conf: str, site: str, key: str, readings: str) -> str:
    was = keys(conf, site)
    assert was is not None
    for name, old, new in ((account(site), was[0], key), (f"{account(site)}_READINGS", was[1], readings)):
        conf = conf.replace(block(conf, name), block(conf, name).replace(f"nkey: {old},", f"nkey: {new},"))
    return conf


def add_to_relay(text: str, site: str, domains: list[str], alone: bool = False) -> str:
    """The hub's Relay config with one more site in ``topology.sites``. One that works alone pages its own people, so
    the hub's pager is then only for what the hub's own Dispatch says."""
    was = yaml.safe_load(text)
    top = was.get("topology", {})
    missing = [d for d in domains if d not in top.get("domains", {})]
    if missing:
        raise Failed(f"The hub doesn't carry {', '.join(missing)} yet, so it would copy none of it. "
            "Add it to topology.domains in its Relay config, "
                     "with how long to keep it, and run this again.")  # fmt: skip
    if alone:
        text = own_pages(text, str(was.get("site")), site)
        was = yaml.safe_load(text)
    if site in top.get("sites", []):
        return text
    new = re.sub(r"(?m)^(  sites: \[[^\]]*)\]", rf"\g<1>, {site}]", text, count=1)
    want = was | {"topology": top | {"sites": [*top.get("sites", []), site]}}
    if yaml.safe_load(new) != want:
        raise Failed(
            f"Couldn't add {site} to topology.sites in the hub's Relay config: it has to be one line, as sites: [lake, hewie]."
        )
    return new


def own_pages(text: str, hub: str, site: str) -> str:
    """The hub's pager without the pages of a site that sends its own. Everything else stays, such as another site's pages."""
    new = "\n".join(
        re.sub(r"""(match: *["']?)work\.\*\.page\.\*""", rf"\g<1>work.{hub}.page.*", x) if "page: true" in x else x
        for x in text.split("\n")
    )
    left = [
        r["match"]
        for b in yaml.safe_load(new).get("bridges", [])
        for r in b.get("routes") or []
        if isinstance(r, dict) and r.get("page") and takes(str(r.get("match")), f"work.{site}.page.sent")
    ]
    if left:
        raise Failed(f"The hub's pager delivers {', '.join(left)}, which has {site}'s pages in it: its people would be "
                     "paged twice. "
                     f"Give it work.{hub}.page.* in the hub's Relay config, and run this again.")  # fmt: skip
    return new


def takes(pattern: str, subject: str) -> bool:
    """Whether a NATS pattern has a subject in it."""
    want, got = pattern.split("."), subject.split(".")
    if want[-1] == ">":
        want, got = want[:-1], got[: len(want) - 1]
    return len(want) == len(got) and all(w in ("*", g) for w, g in zip(want, got, strict=True))
