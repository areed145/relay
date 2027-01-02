"""Tailscale, for a site that has no network to its hub yet. A site with one of its own needs none of this.

It is installed from Tailscale itself, after a yes, and signing in happens on Tailscale's own page. ``TS_AUTHKEY`` in the
environment takes the place of that page, and ``TS_LOGIN_SERVER`` that of Tailscale's server, such as a Headscale.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable

from links import Failed

TAG = re.compile(r"tag:[a-z][a-z0-9-]*")
OWN = ipaddress.ip_network("100.64.0.0/10")  # what a tailnet gives its machines
INSTALL = "curl -fsSL https://tailscale.com/install.sh | sh"


def address() -> str | None:
    """This machine's address there, which stays the same, or None while it isn't on one. Not its name: a container may not
    find that."""
    if shutil.which("tailscale") is None:
        return None
    got = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True)
    found = re.search(r"^100\.[\d.]+$", got.stdout, re.M) if not got.returncode else None
    return found[0] if found else None


def routed(host: str) -> bool:
    """Whether a tailnet has this address only through a router of it, such as a hub's own at home. Linux takes them if told."""
    try:
        return ipaddress.ip_address(host) not in OWN
    except ValueError:  # a name, which the tailnet has or not
        return False


def untagged(tag: str | None) -> str:
    """What to say of a machine that is on a tailnet without the tag that it was to have, or ""."""
    if not tag or not address():
        return ""
    got = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True)
    try:
        has = json.loads(got.stdout)["Self"].get("Tags") or []
    except (ValueError, KeyError, AttributeError):
        has = []
    return "" if tag in has else (
        f"This machine isn't {tag} on Tailscale, so nothing holds it to what a site needs there. To change that, "
        "remove it from the tailnet, run sudo tailscale logout here, and run the same line before you let it in.")  # fmt: skip


def connect(agree: Callable[[str], bool], tag: str | None = None, hub: str = "") -> str:
    """Puts this machine on a tailnet, if it isn't on one, and gives its address there. With ``tag`` it is that there, and not
    a machine of the person who signs in, which may reach whatever they may."""
    if at := address():
        return at
    lacks = shutil.which("tailscale") is None
    what = "Installs Tailscale with its own installer, and then you sign in" if lacks else "Tailscale is here. You sign in"
    takes = f" It takes the tailnet's routes too, to get to {hub}. Say no if this machine's own network has such addresses."
    if not agree(f"{what} on the page that it names.{takes if routed(hub) else ''}"):
        raise Failed("This machine isn't on Tailscale. Nothing was changed.")
    if lacks and subprocess.run(["sh", "-c", INSTALL]).returncode or shutil.which("tailscale") is None:
        raise Failed("Tailscale wasn't installed. How to do it by hand: https://tailscale.com/download/linux")
    line = [*(["sudo"] if os.geteuid() else []), "tailscale", "up"]
    server, key = os.environ.get("TS_LOGIN_SERVER"), os.environ.get("TS_AUTHKEY")
    line += [f"--advertise-tags={tag}"] if tag and not (server and key) else []  # Headscale has them from the key only
    line += ["--accept-routes"] if routed(hub) else []
    if server:
        line += ["--login-server", server]
    with tempfile.NamedTemporaryFile("w", suffix=".key") as f:  # not on the line, where others on the machine can read it
        if key:
            f.write(key)
            f.flush()
            line += ["--auth-key", f"file:{f.name}"]
        done = subprocess.run(line)
    if done.returncode or not (at := address()):
        raise Failed("This machine isn't on Tailscale yet. Run the same line again to go on.")
    return at
