"""Add the synthetic sites to a hub's own configuration files, without changing those files.

    python deploy/sims/add.py --to /root/ops-os/sims nats=hub.conf relay=relay.yaml helm=helm.yaml dispatch=dispatch.yaml \\
        conn=conn.yaml sigint=access.yaml

Each file named is read, what ``lake/`` has for that piece is added, and the result is written to ``--to`` under the
piece's own name (``hub.conf`` for NATS). Sigint's is the file that ``SIGINT_ACCESS`` names, and ``sigint=`` is for a hub that
has none. ``lake/compose.*.yaml`` have the pieces read those. So taking the synthetic sites away is
starting the pieces without that file.

It only adds. Where the hub's file has something else under the same name, such as a real person called ``mia``, it says
so and writes nothing: made-up people must never share a name with real ones. Comments aren't carried over.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import yaml

LAKE = Path(__file__).resolve().parent / "lake"
SITES = ("northfield", "harbor", "ocant")
# lists that take more entries
GROWS = {("topology", "sites"), ("state", "routes"), ("http", "callers"), ("callers",), ("bridges",), ("map", "backgrounds")}
GROWS |= {("cameras",)}


class Clash(Exception):
    """The hub's file has something else there already."""


def added(have: Any, more: Any, at: tuple[str, ...] = ()) -> Any:
    """``have`` with ``more`` in it."""
    if have is None or have == more:
        return more
    if isinstance(have, dict) and isinstance(more, dict):
        return have | {k: added(have.get(k), v, (*at, str(k))) for k, v in more.items()}
    if isinstance(have, list) and isinstance(more, list) and at in GROWS:
        out = list(have)
        for item in more:
            name = item.get("name") if isinstance(item, dict) else None
            same = next((i for i, x in enumerate(out) if x == item or (name and x.get("name") == name)), None)
            if same is None:
                out.append(item)
            elif at == ("bridges",):  # a bridge the hub has gains what is new in it
                out[same] = added(out[same], item, (*at, str(name)))
            elif at == ("map", "backgrounds") and out[same] | {"projects": []} == item | {"projects": []}:  # for the hub's too
                out[same] = item | {"projects": list(dict.fromkeys([*out[same]["projects"], *item["projects"]]))}
            elif out[same] != item:
                raise Clash(f"{'.'.join(at)} has another {name} already")
        return out
    raise Clash(f"{'.'.join(at)} is {have!r} already")


def link(conf: str) -> str:
    """NATS's file, where the simulators' machine links in as a user who may speak only for the synthetic sites. With one
    password for every link, whoever has it speaks for the houses, and can delete the hub's streams."""
    if "user: sims" in conf:
        return conf
    shared = re.search(r"authorization\s*\{([^{}]*)\}", conf)
    out, n = re.subn(r"(leafnodes\s*\{[^{}]*)authorization\s*\{([^{}]*)\}", r"\1", conf)
    asks = {"user: leaf", "password: $LEAF_NATS_PASSWORD", "account: HOME"}
    if shared and (n != 1 or not asks <= {x.strip() for x in shared[1].splitlines()}):  # hub.sitekeys.conf has none
        raise Clash("NATS's leafnodes have another authorization than deploy/nats/hub.conf: add the user sims by hand")
    # Only what the hub needs to copy the sites' streams. Never _INBOX, $JS.ACK or the hub's own $JS.API: in there are the
    # answers, messages and acknowledgments of every house, and a link that has them can overhear, forge or lose one.
    subjects = [f"*.{s}.*.*" for s in SITES]
    says = [*subjects, *(f"relay.dlq.{s}.>" for s in SITES), *(f"$JS.S.{s}.>" for s in SITES), "$JSC.R.>"]
    flow = [f"$JS.FC.{stream}_{s.upper()}.>" for s in SITES for stream in ("SITE", "DLQ")]
    hears = [*subjects, *(f"$JS.{s}.API.>" for s in SITES), *flow]

    def quoted(names: list[str]) -> str:
        return ", ".join(f'"{x}"' for x in names)

    houses = """
      # Each link comes as a user of its own. The other houses', as before:
      { user: leaf, password: $LEAF_NATS_PASSWORD }"""
    users = f"""{houses if shared else ""}
      # The simulators' machine (deploy/sims): the synthetic sites and nothing else.
      {{ user: sims, password: $SIMS_NATS_PASSWORD,
        permissions: {{
          publish: {{ allow: [{quoted(says)}] }}
          subscribe: {{ allow: [{quoted(hears)}] }}
        }} }}"""
    out, n = re.subn(r"(HOME\s*\{.*?users:\s*\[)", lambda m: m[1] + users, out, count=1, flags=re.S)
    if n != 1:
        raise Clash("NATS's file has no account HOME with users: add the user sims by hand")
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("files", nargs="+", metavar="PIECE=FILE", help="a piece in lake/, or nats, and its own file")
    p.add_argument("--to", type=Path, required=True, help="the folder to write the new files to")
    a = p.parse_args()
    out: dict[str, str] = {}
    try:
        for given in a.files:
            piece, _, file = given.partition("=")
            text = Path(file).read_text() if file or piece != "sigint" else ""
            if piece == "nats":
                out["hub.conf"] = link(text)
            elif (LAKE / f"{piece}.yaml").exists() and piece != "historians":
                new = added(yaml.safe_load(text) or None, yaml.safe_load((LAKE / f"{piece}.yaml").read_text()))
                head = f"# Written by add.py from {file or 'nothing'}: change that file, and run it again.\n"
                out[f"{piece}.yaml"] = head + yaml.safe_dump(new, sort_keys=False, allow_unicode=True, width=130)
            else:
                p.error(f"{piece} gains nothing: nats, relay, helm, dispatch, conn, sigint and lattice do")
    except Clash as e:
        print(f"{given}: {e}. Nothing was written.", file=sys.stderr)
        return 1
    a.to.mkdir(parents=True, exist_ok=True)
    for name, text in out.items():
        (a.to / name).write_text(text)
        print(f"wrote {a.to / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
