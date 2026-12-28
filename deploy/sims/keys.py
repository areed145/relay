"""Make the synthetic sites' keys, and the two files that hold them, without showing one.

    python deploy/sims/keys.py --hub 192.0.2.10 --sims 192.0.2.20

``deploy/sims/sims.env`` is for the simulators' machine, and ``deploy/sims/lake/sims.env`` for the hub's. The first holds no
key that can change anything real: it may speak on NATS for the synthetic sites, read Dispatch and Helm, and act at
Conn as the made-up crews. It needs only Python. Run it once: another run stops rather than replace the keys.
"""

from __future__ import annotations

import argparse
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEYS = ("SIMS_NATS_PASSWORD", "SIMS_INFLUX_TOKEN", "SIMS_DISPATCH_TOKEN", "SIMS_HELM_TOKEN", "SIM_TOKEN")
ONBOARD = ("ONBOARD_DISPATCH_TOKEN", "ONBOARD_HELM_TOKEN")  # for tools/onboard.py, on the hub's machine only


def files(hub: str, sims: str, site: str, deployment: str, wells: int, seed: str) -> tuple[dict[str, str], dict[str, str]]:
    """What the simulators' machine gets, and what the hub's gets."""
    crews = re.findall(r"\$\{(CREW_\w+)\}", (HERE / "lake" / "conn.yaml").read_text())
    # a letter first, since NATS can take one that starts with a digit for a number
    key = {name: f"p{secrets.token_hex(24)}" for name in (*KEYS, *ONBOARD, *crews, "INFLUX_PASSWORD")}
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
        "HISTORIAN_URL": "http://127.0.0.1:8086",
        "HISTORIAN_TOKEN": key["SIMS_INFLUX_TOKEN"],
        "INFLUX_PASSWORD": key["INFLUX_PASSWORD"],
        "SIM_HOST": "0.0.0.0",
        "SIM_TOKEN": key["SIM_TOKEN"],
        "WELLS": str(wells),
        "SEED": seed,
        **crew,
    }
    there = {"SIMS_URL": f"http://{sims}"} | {name: key[name] for name in (*KEYS, *ONBOARD)} | crew
    return here, there


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--hub", required=True, help="the hub's machine, as the simulators' machine reaches it")
    p.add_argument("--sims", required=True, help="the simulators' machine, as the hub's reaches it")
    p.add_argument("--site", default="lake", help="the hub's own site id (default lake)")
    p.add_argument("--deployment", default="home", help="the hub's deployment (default home)")
    p.add_argument("--wells", type=int, default=200, help="how large the oilfield is (default 200)")
    p.add_argument("--seed", default="1", help="what goes wrong, and when, follows from it (default 1)")
    a = p.parse_args()
    where = (HERE / "sims.env", HERE / "lake" / "sims.env")
    if there := [str(f) for f in where if f.exists()]:
        print(f"{' and '.join(there)} exist already. Nothing was written.", file=sys.stderr)
        return 1
    for file, values in zip(where, files(a.hub, a.sims, a.site, a.deployment, a.wells, a.seed), strict=True):
        file.touch(mode=0o600)
        file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        print(f"wrote {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
