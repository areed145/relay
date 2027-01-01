"""Make the synthetic sites' keys, and the files that hold them, without showing one.

    python deploy/sims/keys.py --hub 192.0.2.10 --sims 192.0.2.20

``deploy/sims/sims.env`` is for the simulators' machine. It holds no key that can change anything real: it may speak on NATS for
the synthetic sites, read what is theirs in Dispatch, Helm and Lattice, act at Conn as the made-up crews, and know Conn by the
key it asks for a practice with. The files in
``deploy/sims/lake`` are for the hub's machine: one for each piece, with the keys that its own settings name and no other, and
``onboard.env`` for ``tools/onboard.py``. It needs only Python. Run it once: another run stops rather than replace the keys.

    python deploy/sims/keys.py --split

is for a hub from before each piece had a file of its own. It keeps the keys in ``deploy/sims/lake/sims.env``, makes those that
are new since, and writes the pieces' files.

    python deploy/sims/keys.py --more

is for a hub that has those files already, when a newer version of this repository asks for a key they don't have. It adds what is
missing and changes no key. A new crew's keys, and Conn's for a practice, are for the simulators' machine too: those go in
``deploy/sims/sims.more.env``, to add to its ``sims.env``. ``badge.env`` is what Badge's own ``deploy/lake.env`` holds.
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
ONBOARD = ("ONBOARD_DISPATCH_TOKEN", "ONBOARD_HELM_TOKEN", "ONBOARD_SIGINT_TOKEN", "ONBOARD_LATTICE_TOKEN", "ONBOARD_BADGE_TOKEN")
PRACTICE = "SIMS_PRACTICE_TOKEN"  # Conn asks the simulators for an upset with it, for a person who wants to practice
HUB = ("DISPATCH_SIGINT_TOKEN", "DISPATCH_BADGE_TOKEN", "BADGE_TOKEN")  # between two pieces there, and Badge's own
PIECES = ("nats", "relay", "sigint", "helm", "dispatch", "conn", "lattice", "badge")
WELLS = 200  # lake/conn.yaml lists the cameras of a field of this size


def named(piece: str) -> set[str]:
    """The keys that a piece's own settings name."""
    if piece == "nats":  # add.py writes its user
        return {"SIMS_NATS_PASSWORD"}
    if piece == "badge":  # its settings are in its own repository, deploy/badge.lake.yaml
        return {"BADGE_TOKEN", "ONBOARD_BADGE_TOKEN", "DISPATCH_BADGE_TOKEN"}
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
    key = {name: new() for name in (*KEYS, PRACTICE, *ONBOARD, *HUB, *crews, "INFLUX_PASSWORD")}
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
        PRACTICE: key[PRACTICE],
        "WELLS": str(wells),
        "SEED": seed,
        **crew,
    }
    there = {"SIMS_URL": f"http://{sims}"} | {name: key[name] for name in (*KEYS, PRACTICE, *ONBOARD, *HUB)} | crew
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


def read(file: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in file.read_text().splitlines() if "=" in line and not line.startswith("#"))


def more() -> int:
    """Add each key that a piece's file should have and doesn't. Every key that is there stays."""
    lake = HERE / "lake"
    have = {p: read(f) for p in (*PIECES, "onboard") if (f := lake / f"{p}.env").exists()}
    if "onboard" not in have or "dispatch" not in have:
        print(f"{lake} doesn't have the pieces' files yet: run this with --hub and --sims, or --split.", file=sys.stderr)
        return 1
    there = {k: v for d in have.values() for k, v in d.items()}
    crews = re.findall(r"\$\{(CREW_\w+)\}", (lake / "conn.yaml").read_text())
    made = {k: new() for k in (PRACTICE, *ONBOARD, *HUB, *crews) if k not in there}
    wrote = False
    if both := {k: v for k, v in made.items() if k in (PRACTICE, *crews)}:
        theirs = HERE / "sims.more.env"
        if done := write({theirs: both}):  # from an earlier run: it has keys that the pieces' files don't
            return done
        print(f"Add what is in {theirs} to sims.env on the simulators' machine, and then remove it here.")
    for piece, wanted in apart(there | made).items():
        file = lake / f"{piece}.env"
        if missing := {k: v for k, v in wanted.items() if k not in have.get(piece, {})}:
            file.touch(mode=0o600)
            text = file.read_text()
            lines = [*([text.rstrip("\n")] if text.strip() else []), *(f"{k}={v}" for k, v in missing.items())]
            file.write_text("\n".join(lines) + "\n")
            print(f"added {', '.join(missing)} to {file}")
            wrote = True
    if not wrote:
        print("Every file has its keys. Nothing was changed.")
    return 0


def split() -> int:
    old = HERE / "lake" / "sims.env"
    if not old.exists():
        print(f"{old} isn't there, so there is nothing to split.", file=sys.stderr)
        return 1
    there = read(old)
    made = {k: new() for k in (*KEYS, PRACTICE, *ONBOARD, *HUB) if k not in there}
    if done := write({HERE / "lake" / f"{p}.env": v for p, v in apart(there | made).items()}):
        return done
    if made:
        print(f"made {', '.join(made)}")
    if "SIMS_LATTICE_TOKEN" in made:
        print("The simulators' machine needs LATTICE_TOKEN in its sims.env: SIMS_LATTICE_TOKEN, which is in lake/lattice.env.")
    if PRACTICE in made:
        print(f"It needs {PRACTICE} there too, which is in lake/conn.env.")
    print(f"Remove {old} once every piece runs without it.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--split", action="store_true", help="only give each piece its own file, from lake/sims.env")
    p.add_argument("--more", action="store_true", help="only add the keys that the pieces' files don't have yet")
    p.add_argument("--hub", help="the hub's machine, as the simulators' machine reaches it")
    p.add_argument("--sims", help="the simulators' machine, as the hub's reaches it")
    p.add_argument("--site", default="lake", help="the hub's own site id (default lake)")
    p.add_argument("--deployment", default="home", help="the hub's deployment (default home)")
    p.add_argument("--wells", type=int, default=WELLS, help=f"how large the oilfield is (default {WELLS})")
    p.add_argument("--seed", default="1", help="what goes wrong, and when, follows from it (default 1)")
    a = p.parse_args()
    if a.split:
        return split()
    if a.more:
        return more()
    if not a.hub or not a.sims:
        p.error("--hub and --sims are needed, or --split or --more")
    here, there = files(a.hub, a.sims, a.site, a.deployment, a.wells, a.seed)
    return write({HERE / "sims.env": here} | {HERE / "lake" / f"{piece}.env": v for piece, v in apart(there).items()})


if __name__ == "__main__":
    sys.exit(main())
