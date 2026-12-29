"""Make the synthetic sites' keys, and the files that hold them, without showing one.

    python deploy/sims/keys.py --hub 192.0.2.10 --sims 192.0.2.20

``deploy/sims/sims.env`` is for the simulators' machine. It holds no key that can change anything real: it may speak on NATS for
the synthetic sites, read what is theirs in Dispatch, Helm and Lattice, and act at Conn as the made-up crews. The files in
``deploy/sims/lake`` are for the hub's machine: one for each piece, with the keys that its own settings name and no other, and
``onboard.env`` for ``tools/onboard.py``. It needs only Python. Run it once: another run stops rather than replace the keys.

    python deploy/sims/keys.py --split

is for a hub from before each piece had a file of its own. It keeps the keys in ``deploy/sims/lake/sims.env``, makes those that
are new since, and writes the pieces' files.
"""

from __future__ import annotations

import argparse
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEYS = ("SIMS_NATS_PASSWORD", "SIMS_INFLUX_TOKEN", "SIMS_DISPATCH_TOKEN", "SIMS_HELM_TOKEN", "SIMS_LATTICE_TOKEN", "SIM_TOKEN")
# for tools/onboard.py, on the hub's machine only
ONBOARD = ("ONBOARD_DISPATCH_TOKEN", "ONBOARD_HELM_TOKEN", "ONBOARD_SIGINT_TOKEN", "ONBOARD_LATTICE_TOKEN")
HUB = ("DISPATCH_SIGINT_TOKEN",)  # between two pieces there
PIECES = ("nats", "relay", "sigint", "helm", "dispatch", "conn", "lattice")


def named(piece: str) -> set[str]:
    """The keys that a piece's own settings name."""
    if piece == "nats":  # add.py writes its user
        return {"SIMS_NATS_PASSWORD"}
    texts = [(HERE / "lake" / f"{x}.yaml").read_text() for x in (piece, *(["historians"] if piece == "sigint" else []))]
    return {x for t in texts for y in re.findall(r"\$\{(\w+)\}|token_env: (\w+)", t) for x in y if x}


def apart(there: dict[str, str]) -> dict[str, dict[str, str]]:
    """The hub's keys, by the file that each goes in."""
    out = {p: {k: v for k, v in there.items() if k in named(p)} for p in PIECES}
    return out | {"onboard": {k: there[k] for k in ONBOARD}}


def new() -> str:
    return f"p{secrets.token_hex(24)}"  # a letter first, since NATS can take one that starts with a digit for a number


def files(hub: str, sims: str, site: str, deployment: str, wells: int, seed: str) -> tuple[dict[str, str], dict[str, str]]:
    """What the simulators' machine gets, and what the hub's gets."""
    crews = re.findall(r"\$\{(CREW_\w+)\}", (HERE / "lake" / "conn.yaml").read_text())
    key = {name: new() for name in (*KEYS, *ONBOARD, *HUB, *crews, "INFLUX_PASSWORD")}
    crew = {name: key[name] for name in crews}
    here = {
        "DEPLOYMENT": deployment,
        "HUB_SITE": site,
        "HUB_LEAF_URL": f"nats-leaf://sims:{key['SIMS_NATS_PASSWORD']}@{hub}:7422",
        "LATTICE_URL": f"http://{hub}:8095",
        "DISPATCH_URL": f"http://{hub}:8100",
        "HELM_URL": f"http://{hub}:8102",
        "CONN_URL": f"http://{hub}:8110",
        "DISPATCH_TOKEN": key["SIMS_DISPATCH_TOKEN"],
        "HELM_TOKEN": key["SIMS_HELM_TOKEN"],
        "LATTICE_TOKEN": key["SIMS_LATTICE_TOKEN"],
        "HISTORIAN_URL": "http://127.0.0.1:8086",
        "HISTORIAN_TOKEN": key["SIMS_INFLUX_TOKEN"],
        "INFLUX_PASSWORD": key["INFLUX_PASSWORD"],
        "SIM_HOST": "0.0.0.0",
        "SIM_TOKEN": key["SIM_TOKEN"],
        "WELLS": str(wells),
        "SEED": seed,
        **crew,
    }
    there = {"SIMS_URL": f"http://{sims}"} | {name: key[name] for name in (*KEYS, *ONBOARD, *HUB)} | crew
    return here, there


def write(files: dict[Path, dict[str, str]]) -> int:
    """Write each file for its owner's eyes only, or nothing when one is there already."""
    if there := [str(f) for f in files if f.exists()]:
        print(f"{' and '.join(there)} exist already. Nothing was written.", file=sys.stderr)
        return 1
    for file, values in files.items():
        file.touch(mode=0o600)
        file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        print(f"wrote {file}")
    return 0


def split() -> int:
    old = HERE / "lake" / "sims.env"
    if not old.exists():
        print(f"{old} isn't there, so there is nothing to split.", file=sys.stderr)
        return 1
    there = dict(line.split("=", 1) for line in old.read_text().splitlines() if "=" in line)
    more = {k: new() for k in (*KEYS, *ONBOARD, *HUB) if k not in there}
    if done := write({HERE / "lake" / f"{p}.env": v for p, v in apart(there | more).items()}):
        return done
    if more:
        print(f"made {', '.join(more)}")
    if "SIMS_LATTICE_TOKEN" in more:
        print("The simulators' machine needs LATTICE_TOKEN in its sims.env: SIMS_LATTICE_TOKEN, which is in lake/lattice.env.")
    print(f"Remove {old} once every piece runs without it.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--split", action="store_true", help="only give each piece its own file, from lake/sims.env")
    p.add_argument("--hub", help="the hub's machine, as the simulators' machine reaches it")
    p.add_argument("--sims", help="the simulators' machine, as the hub's reaches it")
    p.add_argument("--site", default="lake", help="the hub's own site id (default lake)")
    p.add_argument("--deployment", default="home", help="the hub's deployment (default home)")
    p.add_argument("--wells", type=int, default=200, help="how large the oilfield is (default 200)")
    p.add_argument("--seed", default="1", help="what goes wrong, and when, follows from it (default 1)")
    a = p.parse_args()
    if a.split:
        return split()
    if not a.hub or not a.sims:
        p.error("--hub and --sims are needed, or --split")
    here, there = files(a.hub, a.sims, a.site, a.deployment, a.wells, a.seed)
    return write({HERE / "sims.env": here} | {HERE / "lake" / f"{piece}.env": v for piece, v in apart(there).items()})


if __name__ == "__main__":
    sys.exit(main())
