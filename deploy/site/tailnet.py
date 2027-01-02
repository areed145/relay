"""Tailscale, for a site that has no network to its hub yet. A site with one of its own needs none of this.

It is installed from Tailscale itself, after a yes, and signing in happens on Tailscale's own page. ``TS_AUTHKEY`` in the
environment takes the place of that page, and ``TS_LOGIN_SERVER`` that of Tailscale's server, such as a Headscale.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable

from links import Failed

INSTALL = "curl -fsSL https://tailscale.com/install.sh | sh"


def address() -> str | None:
    """This machine's address there, which stays the same, or None while it isn't on one. Not its name: a container may not
    find that."""
    if shutil.which("tailscale") is None:
        return None
    got = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True)
    found = re.search(r"^100\.[\d.]+$", got.stdout, re.M) if not got.returncode else None
    return found[0] if found else None


def connect(agree: Callable[[str], bool]) -> str:
    """Puts this machine on a tailnet, if it isn't on one, and gives its address there."""
    if at := address():
        return at
    lacks = shutil.which("tailscale") is None
    what = "Installs Tailscale with its own installer, and then you sign in" if lacks else "Tailscale is here. You sign in"
    if not agree(f"{what} on the page that it names."):
        raise Failed("This machine isn't on Tailscale. Nothing was changed.")
    if lacks and subprocess.run(["sh", "-c", INSTALL]).returncode or shutil.which("tailscale") is None:
        raise Failed("Tailscale wasn't installed. How to do it by hand: https://tailscale.com/download/linux")
    line = [*(["sudo"] if os.geteuid() else []), "tailscale", "up"]
    if server := os.environ.get("TS_LOGIN_SERVER"):
        line += ["--login-server", server]
    with tempfile.NamedTemporaryFile("w", suffix=".key") as f:  # not on the line, where others on the machine can read it
        if key := os.environ.get("TS_AUTHKEY"):
            f.write(key)
            f.flush()
            line += ["--auth-key", f"file:{f.name}"]
        done = subprocess.run(line)
    if done.returncode or not (at := address()):
        raise Failed("This machine isn't on Tailscale yet. Run the same line again to go on.")
    return at
